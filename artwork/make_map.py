#!/usr/bin/env python3
"""'The Isle of Beasts': an illuminated map composed from this pack's cutouts.
Every creature, building, ship, tree and border is a cutout; the parchment,
sea wash, coastline and compass lines are generated here.
Run from anywhere: .venv/bin/python artwork/make_map.py"""
import json, math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as nd

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
PICK = json.loads((HERE / "picks.json").read_text())
W, H = 4800, 3400
rng = np.random.default_rng(11)

def noise(scale, octaves=5, seed=0):
    r = np.random.default_rng(seed); out = np.zeros((H, W), np.float32); amp = 1.0
    for o in range(octaves):
        s = max(2, scale / 2 ** o)
        g = r.standard_normal((int(H / s) + 4, int(W / s) + 4)).astype(np.float32)
        im = Image.fromarray(g).resize((int(g.shape[1] * s), int(g.shape[0] * s)), Image.BICUBIC)
        out += amp * np.asarray(im)[:H, :W]; amp *= 0.5
    return out / out.std()

yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
# --- land
def blob(cx, cy, rx, ry): return 1 - np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2)
n = noise(620, 6, 5) * 0.13
field = np.maximum.reduce([blob(2420, 1800, 1500, 1060), blob(3230, 1420, 760, 640), blob(1650, 2150, 780, 620),
                           blob(2650, 1080, 520, 420), blob(720, 1240, 330, 250) * .8, blob(4110, 2600, 380, 260) * .8, blob(1130, 590, 260, 170) * .7]) + n
land = nd.gaussian_filter((field > 0.06).astype(np.float32), 3) > .5
lab, k = nd.label(land); sz = nd.sum(land, lab, range(1, k + 1)); land = np.isin(lab, np.flatnonzero(sz > 30000) + 1)
land = nd.binary_fill_holes(land)
d_out = nd.distance_transform_edt(~land).astype(np.float32); d_in = nd.distance_transform_edt(land).astype(np.float32)
# --- parchment
stain = noise(900, 6, 1); fine = noise(9, 3, 2); fib = nd.gaussian_filter1d(rng.standard_normal((H, W)).astype(np.float32), 14, axis=1); fib /= fib.std()
base = np.array([233, 214, 172], np.float32) + (stain * 6 + fine * 2.2 + fib * 1.6)[..., None] * np.array([1, 1.02, 1.1], np.float32)
col = base.copy()
wash = np.clip(0.62 - d_out / 1500 + noise(300, 5, 3) * 0.05, .34, .7)          # sea wash, deeper at the coast
sea = np.array([122, 158, 158], np.float32)
so = ndsm = nd.gaussian_filter((~land).astype(np.float32), 2)
col = col * (1 - (wash * so)[..., None]) + sea * (wash * so)[..., None] + (fine * 2 * so)[..., None]
tint = np.clip(1 - d_in / 170, 0, 1) * (1 - so) * .33                           # ochre rim inside the coast
col = col * (1 - tint[..., None]) + np.array([178, 140, 72], np.float32) * tint[..., None]
green = np.clip(noise(480, 4, 8) * .16 + .04, 0, .26) * (1 - so) * np.clip(d_in / 160, 0, 1)
col = col * (1 - green[..., None]) + np.array([136, 150, 88], np.float32) * green[..., None]
wob = noise(60, 3, 4) * 1.6
for dist, a, w in ((0, .92, 4.2), (20, .5, 1.8), (42, .38, 1.5), (70, .27, 1.3), (106, .18, 1.2)):   # coast + ripple lines
    l = np.exp(-((np.where(land, -d_in, d_out) - dist + (wob if dist else 0)) / w) ** 2) * a
    col = col * (1 - l[..., None]) + np.array([62, 48, 40], np.float32) * l[..., None]
img = Image.fromarray(np.clip(col, 0, 255).astype(np.uint8)).convert("RGBA")

# --- compass lines over the sea
CX, CY = 800, 2640
lines = Image.new("RGBA", (W, H)); d = ImageDraw.Draw(lines)
for (ox, oy) in ((CX, CY), (4060, 820)):
    for i in range(32):
        a = i * math.pi / 16; c = [(120, 40, 30, 105), (50, 90, 60, 80), (70, 55, 45, 70), (50, 90, 60, 80)][i % 4]
        d.line([(ox, oy), (ox + 6500 * math.cos(a), oy + 6500 * math.sin(a))], fill=c, width=3)
la = np.asarray(lines).copy(); la[..., 3] = (la[..., 3] * so).astype(np.uint8); img.alpha_composite(Image.fromarray(la))

# --- pasting cutouts
used = []
def load(key):
    f = PICK[key]; used.append(f); return Image.open(ROOT / f).convert("RGBA")
def put(key, x, y, h=None, w=None, flip=False, rot=0, sea=False, fade=0):
    """Centre x, bottom y. Soft contact shadow + slight tone toward the parchment."""
    im = load(key)
    im = im.crop(im.getchannel("A").getbbox())
    s = h / im.height if h else w / im.width
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    if flip: im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if rot: im = im.rotate(rot, Image.BICUBIC, expand=True)
    a = np.asarray(im).astype(np.float32).copy()
    a[..., :3] = a[..., :3] * .93 + np.array([206, 180, 130]) * .07
    if fade:                                                                  # hull sinks into the water
        m = np.clip((a.shape[0] - np.arange(a.shape[0])) / (fade * a.shape[0]), 0, 1)[:, None]; a[..., 3] *= m
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    p = 40; sh = Image.new("L", (im.width + 2 * p, im.height + 2 * p)); sh.paste(im.getchannel("A"), (p, p))
    sh = sh.filter(ImageFilter.GaussianBlur(9)).point(lambda v: int(v * .42))
    X, Y = round(x - im.width / 2), round(y - im.height)
    tone = (34, 52, 56) if sea else (72, 48, 24)
    sl = Image.new("RGBA", sh.size, tone + (0,)); sl.putalpha(sh)
    layer = Image.new("RGBA", (W, H)); layer.paste(sl, (X - p + 7, Y - p + 9)); img.alpha_composite(layer)
    layer = Image.new("RGBA", (W, H)); layer.paste(im, (X, Y)); img.alpha_composite(layer)

exec((HERE / "layout.py").read_text())
# --- dotted roads
rd = Image.new("RGBA", (W, H)); dd = ImageDraw.Draw(rd)
for pts in ROADS:
    p = np.array(pts, float); p = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]]); path = []
    for i in range(1, len(p) - 2):                                            # Catmull-Rom curve
        for t in np.linspace(0, 1, 200, endpoint=False):
            path.append(.5 * (2 * p[i] + (p[i+1] - p[i-1]) * t + (2*p[i-1] - 5*p[i] + 4*p[i+1] - p[i+2]) * t**2 + (3*p[i] - p[i-1] - 3*p[i+1] + p[i+2]) * t**3))
    acc, last = 99, path[0]
    for q in path:
        acc += np.hypot(*(q - last)); last = q
        if acc >= 34: dd.ellipse((q[0] - 8, q[1] - 6, q[0] + 8, q[1] + 6), fill=(128, 44, 30, 190)); acc = 0
img.alpha_composite(rd)
for it in sorted(LAND, key=lambda t: t[2]): put(it[0], it[1], it[2], **it[3])
for it in SEA: put(it[0], it[1], it[2], sea=True, **it[3])
for it in TOP: put(it[0], it[1], it[2], **it[3])

# --- border: mirrored strips with square illuminated corners
def strip(key, length, thick):
    s = load(key); s = s.crop(s.getchannel("A").getbbox())
    if s.height > s.width: s = s.rotate(90, expand=True)
    m = max(4, s.height // 12); s = s.crop((m, m, s.width - m, s.height - m))
    s = s.resize((round(s.width * thick / s.height), thick), Image.LANCZOS)
    out = Image.new("RGBA", (length, thick)); x = 0; f = False
    while x < length: out.paste(s.transpose(Image.FLIP_LEFT_RIGHT) if f else s, (x, 0)); x += s.width; f = not f
    return out
def ring(key, off, thick):
    top, side = strip(key, W - 2 * off, thick), strip(key, H - 2 * off, thick)
    img.paste(top, (off, off)); img.paste(top.transpose(Image.FLIP_TOP_BOTTOM), (off, H - off - thick))
    l = side.rotate(90, expand=True); img.paste(l, (off, off)); img.paste(l.transpose(Image.FLIP_LEFT_RIGHT), (W - off - thick, off))
edge = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA"); mask = Image.new("L", (W, H), 255)
ImageDraw.Draw(mask).rectangle((236, 236, W - 237, H - 237), fill=0); img.paste(edge, (0, 0), mask)
ring("strip_main", 84, 116); ring("strip_inner", 206, 34)
dr = ImageDraw.Draw(img)
for o, w in ((80, 5), (200, 4), (241, 5)): dr.rectangle((o, o, W - o, H - o), outline=(58, 36, 24, 255), width=w)
for i, (x, y) in enumerate(((62, 62), (W - 62 - 250, 62), (62, H - 62 - 250), (W - 62 - 250, H - 62 - 250))):
    c = load(f"corner{i + 1}"); bx = c.getchannel("A").getbbox(); c = c.crop(bx); q = min(c.size) * .93
    c = c.crop((round((c.width - q) / 2), round((c.height - q) / 2), round((c.width + q) / 2), round((c.height + q) / 2))).resize((250, 250), Image.LANCZOS)
    bg = Image.new("RGBA", (250, 250), (176, 136, 62, 255)); bg.alpha_composite(c); img.paste(bg, (x, y)); dr.rectangle((x, y, x + 250, y + 250), outline=(58, 36, 24, 255), width=6)

# --- unify: paper grain, warm grade, aged edges
a = np.asarray(img.convert("RGB")).astype(np.float32)
g = 1 + (fine * .014 + fib * .011 + stain * .018)
v = np.minimum.reduce([xx, yy, W - xx, H - yy]); age = np.clip(1 - v / 420, 0, 1) ** 2 * (.20 + .05 * noise(260, 4, 9))
a = a * g[..., None] * np.array([1.0, .985, .945]); a *= (1 - np.clip(age, 0, .5))[..., None] * 1.0 + 0
out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
out.save(HERE / "isle-of-beasts.png", optimize=True); out.resize((1600, round(1600 * H / W)), Image.LANCZOS).save(HERE / "preview.jpg", quality=90)
(HERE / "used.json").write_text(json.dumps(sorted(set(used)), indent=1)); print(len(set(used)), "cutouts,", len(used), "placements")
