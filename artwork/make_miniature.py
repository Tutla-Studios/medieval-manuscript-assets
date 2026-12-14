#!/usr/bin/env python3
"""'The Dragon over the City': a crowded full-page miniature built from the
pack's cutouts. Generated here: pigment grounds, hills, water, sky pattern,
gold dots. Run: .venv/bin/python artwork/make_miniature.py"""
import json, math, random
from functools import lru_cache
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
from scipy import ndimage as nd

HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
P = json.loads((HERE / "miniature_picks.json").read_text())
W, H = 4200, 5600
X0, Y0, X1, Y1 = 560, 600, W - 560, H - 600                    # the miniature inside the margins
INK = (34, 22, 20)
R = random.Random(5); used, count = set(), 0

def noise(w, h, scale, octaves=4, seed=0):
    r = np.random.default_rng(seed); out = np.zeros((h, w), np.float32); amp = 1.0
    for o in range(octaves):
        s = max(2, scale / 2 ** o); g = r.standard_normal((int(h / s) + 4, int(w / s) + 4)).astype(np.float32)
        out += amp * np.asarray(Image.fromarray(g).resize((int(g.shape[1] * s) + 1, int(g.shape[0] * s) + 1), Image.BICUBIC))[:h, :w]; amp *= .5
    return out / out.std()

def rgb(a): return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert("RGBA")

@lru_cache(400)
def load(f):
    im = Image.open(ROOT / f).convert("RGBA"); im = im.crop(im.getchannel("A").getbbox())
    if max(im.size) > 1300: im.thumbnail((1300, 1300), Image.LANCZOS)
    a = im.getchannel("A"); c = ImageEnhance.Contrast(ImageEnhance.Color(im.convert("RGB")).enhance(1.28)).enhance(1.1)
    c.putalpha(a); return c

def put(cv, f, x, y, h=None, w=None, flip=False, rot=0, line=3, maxup=1.5):
    """Centre x, bottom y, inked outline instead of a shadow."""
    global count
    im = load(f); s = h / im.height if h else w / im.width
    s = min(s, maxup); im = im.resize((max(2, round(im.width * s)), max(2, round(im.height * s))), Image.LANCZOS)
    if flip: im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if rot: im = im.rotate(rot, Image.BICUBIC, expand=True)
    p = line + 2; a = np.pad(np.asarray(im), ((p, p), (p, p), (0, 0)))
    m = Image.fromarray(a[..., 3]); o = m.filter(ImageFilter.MaxFilter(2 * line + 1)).filter(ImageFilter.GaussianBlur(.8)) if line else m
    out = Image.new("RGBA", o.size, INK + (0,)); out.putalpha(o); out.alpha_composite(Image.fromarray(a))
    X, Y = round(x - out.width / 2), round(y - out.height)
    l, t = max(0, -X), max(0, -Y); rr, b = min(out.width, cv.width - X), min(out.height, cv.height - Y)
    if rr > l and b > t: cv.alpha_composite(out.crop((l, t, rr, b)), (X + l, Y + t)); used.add(f); count += 1
    return out.width

def deck(key):
    """Endless shuffled supply, so repeats are as far apart as possible."""
    while True:
        xs = P[key][:]; R.shuffle(xs); yield from xs
D = {k: deck(k) for k in P}

# ---------------------------------------------------------------- miniature
MW, MH = X1 - X0, Y1 - Y0
cv = Image.new("RGBA", (MW, MH), (30, 44, 96, 255)); d = ImageDraw.Draw(cv)
# sky: lozenge diaper in azure and vermilion with gold lattice
c = 118
for i in range(-1, MW // c + 2):
    for j in range(-1, 2 * 1900 // c + 2):
        x, y = i * c + (c / 2 if j % 2 else 0), j * c / 2
        d.polygon([(x, y - c / 2), (x + c / 2, y), (x, y + c / 2), (x - c / 2, y)], fill=(160, 34, 28, 255) if j % 2 else (26, 48, 118, 255))
        q = c * .34
        d.polygon([(x, y - q), (x + q, y), (x, y + q), (x - q, y)], outline=(214, 120, 80, 255) if j % 2 else (92, 128, 196, 255), width=2)
for i in range(-40, 80):
    for sgn in (1, -1):
        p = [(i * c + c / 2, 0), (i * c + c / 2 + sgn * 2000, 2000)]
        d.line(p, fill=INK + (255,), width=13); d.line(p, fill=(212, 166, 62, 255), width=8); d.line(p, fill=(248, 220, 130, 255), width=2)
star, bloom = P["star"][0], P["blooms"][1]
for i in range(-1, MW // c + 2):
    for j in range(-1, 2 * 1800 // c + 2):
        x, y = i * c + (c / 2 if j % 2 else 0), j * c / 2
        put(cv, bloom if j % 2 else star, x, y + 21, h=42, line=1)
        d.ellipse((x - 7, y - c / 2 - 7, x + 7, y - c / 2 + 7), fill=(240, 200, 96, 255), outline=INK + (255,), width=2)

def curve(base, amp, seed):
    r = np.random.default_rng(seed); x = np.arange(MW); y = np.full(MW, float(base))
    for k in (1.1, 2.3, 4.1, 7.0): y += amp / k ** .7 * np.sin(x / MW * 2 * np.pi * k + r.uniform(0, 6.3))
    return y
yy, xx = np.mgrid[0:MH, 0:MW].astype(np.float32); grain = noise(MW, MH, 26, 4, 2); cloud = noise(MW, MH, 420, 4, 3)
def ground(y, color, rim, seed):
    """A hill of flat pigment with brush strokes, a pale rim and an ink edge."""
    global cv, d
    t = yy - y[None, :].astype(np.float32); m = np.clip(t, 0, 1)
    a = np.asarray(cv).astype(np.float32).copy(); base = np.array(color, np.float32) + (grain * 5 + cloud * 8)[..., None]
    hatch = (np.sin((t + noise(MW, MH, 90, 2, seed) * 9) / 8.5) > .55) * np.clip(1 - t / 190, 0, 1)
    base = base + hatch[..., None] * np.array([34, 34, 16], np.float32)
    k = np.clip(1 - t / 34, 0, 1)[..., None]; base = base * (1 - k) + np.array(rim, np.float32) * k
    e = np.exp(-(t / 4.5) ** 2)[..., None]; base = base * (1 - e) + np.array(INK, np.float32) * e
    a[..., :3] = a[..., :3] * (1 - m[..., None]) + base * m[..., None]; cv = rgb(a[..., :3]); d = ImageDraw.Draw(cv)

def millefleur(y, depth, n, lo=70, hi=130):
    pts = sorted(((R.uniform(0, MW), R.uniform(20, depth)) for _ in range(n)), key=lambda p: p[1])
    for x, dy in pts:
        b = y[int(min(MW - 1, x))] + dy
        if R.random() < .72: put(cv, next(D["flowers"]), x, b + 40, h=R.uniform(lo, hi), flip=R.random() < .5, line=2)
        else: put(cv, next(D["blooms"]), x, b + 20, h=R.uniform(30, 46), line=2)

def row(key, y, dy, h, step, x=0, end=None, jit=18, flip=None, skip=()):
    """Overlapping row of cutouts standing on curve y. step = share of width used."""
    end = end or MW
    while x < end:
        f = next(D[key]); im = load(f); hh = h * R.uniform(.9, 1.1); w = im.width * min(1.5, hh / im.height)
        if w > hh * 2: hh *= hh * 2 / w; w = im.width * hh / im.height
        cx = x + w / 2
        if not any(a < cx < b for a, b in skip):
            put(cv, f, cx, y[int(min(MW - 1, max(0, cx)))] + dy + R.uniform(-jit, jit), h=hh, flip=R.random() < .5 if flip is None else flip)
        x += w * step

# sky creatures
put(cv, P["sun"][0], 330, 590, h=500); put(cv, P["moon"][0], MW - 210, 520, h=400)
put(cv, P["dragon"][0], 1760, 1050, w=1330, line=4, maxup=2)
for x, y, h in ((760, 250, 130), (640, 560, 150), (980, 420, 120), (2560, 250, 130), (2500, 720, 160), (2760, 800, 130), (900, 720, 140), (1500, 190, 110), (2180, 150, 110), (640, 820, 130)):
    put(cv, next(D["skybirds"]), x, y, h=h, flip=R.random() < .5)
# 1. city on the skyline
y1 = curve(1420, 40, 1); ground(y1 - 40, (92, 112, 62), (172, 178, 96), 1)
for x, w in ((560, 400), (980, 480), (1420, 420), (2480, 400)): put(cv, P["flames"][0], x, 1120, w=w)   # fires behind the roofs
for x in (760, 1230, 2260): put(cv, P["flames"][1], x, 1110, h=300)
row("castles", y1, 40, 520, .72, -60, jit=10)
row("castles", y1, 170, 400, .78, -140, jit=14)
# 2. forest
y2 = curve(1630, 46, 2); ground(y2, (54, 92, 58), (140, 168, 88), 2)
millefleur(y2, 200, 60); row("trees", y2, 90, 330, .62, -50); row("trees", y2, 200, 290, .7, -90)
# 3. the battle
y3 = curve(1950, 40, 3); ground(y3, (150, 128, 62), (222, 196, 110), 3); millefleur(y3, 560, 170)
for i in range(13): put(cv, next(D["banners"]), 130 + i * 240 + R.uniform(-30, 30), y3[min(MW - 1, 130 + i * 240)] + R.uniform(-60, 10), h=R.uniform(210, 270), flip=i > 6)
row("soldiers", y3, 190, 380, .66, -40); row("horses", y3, 330, 430, .74, -60); row("soldiers", y3, 400, 370, 1.35, 60); row("horses", y3, 540, 450, .8, -120)
# 4. townsfolk
y4 = curve(2560, 34, 4); ground(y4, (62, 104, 66), (156, 184, 98), 4); millefleur(y4, 560, 170)
row("people", y4, 190, 400, .74, -30); row("people", y4, 330, 420, .8, -80)
# 5. the court
y5 = curve(2990, 30, 5); ground(y5, (136, 62, 48), (222, 160, 96), 5); millefleur(y5, 520, 160)
mid = [(1130, 1960)]
row("people", y5, 200, 410, .76, -60, skip=mid); row("people", y5, 350, 440, .84, -20, skip=mid)
put(cv, P["king"][1], 1270, y5[1270] + 360, h=600, line=4); put(cv, P["king"][0], 1560, y5[1560] + 390, h=640, line=4); put(cv, P["king"][2], 1850, y5[1850] + 360, h=600, line=4)
# 6. the bestiary meadow
y6 = curve(3420, 30, 6); ground(y6, (34, 66, 52), (128, 160, 86), 6); millefleur(y6, 470, 260)
row("beasts", y6, 160, 250, .86, -20); row("beasts", y6, 300, 270, .9, -70); row("beasts", y6, 420, 250, .95, 10); millefleur(y6 + 300, 150, 60, 60, 95)
# 7. the sea
y7 = curve(3880, 20, 7); ground(y7, (40, 84, 138), (206, 222, 214), 7)
a = np.asarray(cv).astype(np.float32).copy(); t = yy - y7[None, :].astype(np.float32)
ph = (t + 11 * np.sin(xx / 46 + np.floor(t / 34) * 1.9)) % 34; k = (np.exp(-((ph - 17) / 3.2) ** 2) * (t > 30))[..., None]
a[..., :3] = a[..., :3] * (1 - k * .8) + np.array([176, 206, 214]) * k * .8; cv = rgb(a[..., :3]); d = ImageDraw.Draw(cv)
for i, (x, yb, h) in enumerate(((330, 4250, 410), (1000, 4190, 330), (1720, 4240, 300), (2480, 4260, 420))): put(cv, P["ships"][i], x, yb, h=h, flip=i == 3)
put(cv, P["serpent"][0], 1370, 4390, w=520); put(cv, P["mermaid"][0], 700, 4400, h=360); put(cv, P["mermaid"][0], 2080, 4390, h=330, flip=True)
for x, y, w in ((170, 4360, 260), (960, 4350, 230), (1760, 4370, 260), (2420, 4385, 230), (2880, 4370, 270), (2240, 4060, 170), (620, 4010, 180), (1390, 3990, 160), (2880, 4180, 190), (60, 4030, 170), (1960, 4010, 150), (3030, 4040, 150)):
    put(cv, next(D["fish"]), x, y, w=w, flip=R.random() < .5)

# ---------------------------------------------------------------- page
n1, n2 = noise(W, H, 900, 5, 11), noise(W, H, 10, 3, 12)
page = rgb(np.array([232, 212, 168], np.float32) + (n1 * 6 + n2 * 2)[..., None]); pd = ImageDraw.Draw(page)
O = 110                                                        # outer border, then foliage margin, then the frame
# foliage: overlapping scrolls, then gold dots in the gaps, then birds and beasts
inside = (X0 - 70, Y0 - 190, X1 + 70, Y1 + 190)
def margin_pts(step, jit):
    for y in np.arange(O + 60, H - O - 20, step):
        for x in np.arange(O + 60, W - O - 20, step):
            q = (x + R.uniform(-jit, jit), y + R.uniform(-jit, jit))
            if not (inside[0] - 40 < q[0] < inside[2] + 40 and inside[1] - 40 < q[1] < inside[3] + 40): yield q
for x, y in margin_pts(38, 12):
    r = R.uniform(7, 12); pd.ellipse((x - r, y - r, x + r, y + r), fill=(214, 168, 60, 255), outline=INK + (255,), width=3); pd.ellipse((x - r * .5, y - r * .6, x, y - r * .1), fill=(252, 232, 160, 255))
for x, y in margin_pts(175, 26): put(page, next(D["vines"]), x, y + 120, h=R.uniform(200, 270), rot=R.choice((0, 90, 180, 270)) + R.uniform(-20, 20), flip=R.random() < .5, line=2)
for x, y in margin_pts(150, 40): put(page, next(D["blooms"]), x, y, h=R.uniform(40, 62), line=2)
for i in range(13):
    y = 520 + i * 365
    for x, fl in ((330, False), (W - 330, True)): put(page, next(D["crests" if i % 4 == 2 else "beasts"]), x, y + 150, h=250, flip=fl, line=4) if 400 < y < H - 500 else None
for i in range(9):
    x = 560 + i * 385
    for y in (O + 235, H - O - 40): put(page, next(D["beasts" if i % 2 else "skybirds"]), x, y, h=190, flip=R.random() < .5, line=4)

def strip(f, length, thick):
    s = load(f)
    if s.height > s.width: s = s.rotate(90, expand=True)
    m = max(4, s.height // 12); s = s.crop((m, m, s.width - m, s.height - m)); s = s.resize((round(s.width * thick / s.height), thick), Image.LANCZOS)
    out = Image.new("RGBA", (length, thick)); x = 0; fl = False
    while x < length: out.paste(s.transpose(Image.FLIP_LEFT_RIGHT) if fl else s, (x, 0)); x += s.width; fl = not fl
    return out
def ring(f, l, t, r, b, th):
    used.add(f); a, s = strip(f, r - l, th), strip(f, b - t, th); page.paste(a, (l, t)); page.paste(a.transpose(Image.FLIP_TOP_BOTTOM), (l, b - th))
    v = s.rotate(90, expand=True); page.paste(v, (l, t)); page.paste(v.transpose(Image.FLIP_LEFT_RIGHT), (r - th, t))
    for q in ((l, t, r, b), (l + th, t + th, r - th, b - th)): pd.rectangle(q, outline=INK + (255,), width=6)
for q in ((0, 0, W, 30), (0, H - 30, W, H), (0, 0, 30, H), (W - 30, 0, W, H)): pd.rectangle(q, fill=(196, 168, 116, 255))
ring(P["strip"][0], 24, 24, W - 24, H - 24, 92)
# heraldic bands above and below, then the miniature and its frame
for y in (Y0 - 190, Y1 + 10):
    pd.rectangle((X0 - 60, y, X1 + 60, y + 180), fill=(112, 26, 26, 255), outline=INK + (255,), width=6)
    for i in range(80): pd.line([(X0 - 60 + i * 44, y + 4), (X0 - 60 + i * 44 + 88, y + 176)], fill=(168, 62, 44, 255), width=3)
    for i in range(20): put(page, next(D["shields"]), X0 + 2 + i * (X1 - X0 - 4) / 19, y + 168, h=158, line=3)
    for e in (X0 - 60, X1 + 60): pass
page.paste(cv, (X0, Y0)); ring(P["strip"][2], X0 - 60, Y0 - 12, X1 + 60, Y1 + 12, 56)
for x, y in ((20, 20), (W - 250, 20), (20, H - 250), (W - 250, H - 250)):
    s = load(P["corner"][0]); q = round(min(s.size) * .93); s = s.crop((round((s.width - q) / 2), round((s.height - q) / 2), round((s.width + q) / 2), round((s.height + q) / 2))).resize((230, 230), Image.LANCZOS)
    b = Image.new("RGBA", (230, 230), (176, 136, 62, 255)); b.alpha_composite(s); page.paste(b, (x, y)); pd.rectangle((x, y, x + 230, y + 230), outline=INK + (255,), width=7)

# ---------------------------------------------------------------- age and unify: one surface, like paint on vellum
a = np.asarray(page.convert("RGB")).astype(np.float32); rng = np.random.default_rng(4)
relief = nd.gaussian_filter(rng.standard_normal((H, W)).astype(np.float32), 1.4); relief /= relief.std()
cr = np.abs(noise(W, H, 70, 3, 21)); crack = np.exp(-(cr / .018) ** 2) * (noise(W, H, 500, 3, 22) > .3)      # fine craquelure
a *= (1 + relief * .022 + n2 * .018 + n1 * .02)[..., None]; a = a * (1 - .28 * crack[..., None]) + np.array([60, 44, 30]) * .28 * crack[..., None]
loss = nd.gaussian_filter((noise(W, H, 14, 3, 31) + noise(W, H, 400, 3, 32) * .8 > 3.6).astype(np.float32), .8)[..., None]                  # tiny paint losses
a = a * (1 - loss * .6) + np.array([214, 192, 148]) * loss * .6
lum = a.mean(2, keepdims=True); a = a * .94 + (lum * np.array([1.06, .98, .82])) * .06; a *= np.array([1.02, .99, .91])
y, x = np.mgrid[0:H, 0:W]; v = np.minimum.reduce([x, y, W - x, H - y]).astype(np.float32); a *= (1 - .22 * np.clip(1 - v / 260, 0, 1) ** 2)[..., None]
out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)); out.save(HERE / "dragon-over-the-city.png"); out.resize((1500, 2000), Image.LANCZOS).save(HERE / "preview-miniature.jpg", quality=92)
print(len(used), "different cutouts,", count, "placements")
