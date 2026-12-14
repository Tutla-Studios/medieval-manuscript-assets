#!/usr/bin/env python3
"""'The Wheel of All Things': one picture that uses EVERY cutout of the pack exactly
once. A quarter-size id buffer checks that each piece stays visible; buried
ones are brought forward before the real render.
Run: .venv/bin/python artwork/make_everything.py [--plan]"""
import json, math, random, sys, time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
from scipy import ndimage as nd
Image.MAX_IMAGE_PIXELS = None
HERE = Path(__file__).resolve().parent; ROOT = HERE.parent
S = W = H = 12600; E = 120; N = 44                                   # square page, outer edge, gallery grid (3 cells thick)
C0 = (S - 2 * E) / N; ST, BAND = 44, 150
G = E + 3 * C0; SX0 = SY0 = round(G + ST + BAND + ST); SW = SH = S - 2 * SX0; CC = SW / 2
INK = (34, 22, 20); R = random.Random(21)
A = json.loads((ROOT / "manifest.json").read_text())["assets"]; BY = {a["file"]: a for a in A}
TF = json.loads((ROOT / "work/tidy_frames.json").read_text())
HERO = json.loads((HERE / "miniature_picks.json").read_text())

# ---- alpha shape of every cutout from its thumbnail
def info(a):
    al = np.asarray(Image.open(ROOT / a["thumb"]).convert("RGBA"))[..., 3] > 100
    ys, xs = np.nonzero(al)
    if len(ys) < 5: return (0, 0, 1, 1), 1.0, 0.0
    h, w = al.shape; box = (xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h)
    px = np.asarray(Image.open(ROOT / a["thumb"]).convert("RGB"))[al].astype(float).mean(0); a["rgb"] = px
    c = np.cov(np.vstack([xs, -ys])); v, u = np.linalg.eigh(c); ang = math.degrees(math.atan2(u[1, 1], u[0, 1]))
    return box, float(math.sqrt(max(v[0], .01) / v[1])), ang
with ThreadPoolExecutor(8) as ex:
    for a, (b, thin, ang) in zip(A, ex.map(info, A)):
        a["box"], a["thin"], a["ang"] = b, thin, ang
        a["w"], a["h"] = max(2, a["width"] * (b[2] - b[0])), max(2, a["height"] * (b[3] - b[1]))

left = {a["file"] for a in A}
def take(pred, n=None):
    xs = [f for f in sorted(left) if pred(BY[f])]; R.shuffle(xs); xs = xs[:n]; left.difference_update(xs); return xs
def grab(f): left.discard(f); return f
L = lambda *l: (lambda a: a["label"] in l)
# rings of the wheel, inner to outer radius
RAD = dict(dragon=(0, 1060), hoard=(1130, 2530), crowd=(2590, 3370), beasts=(3400, 3650), army=(3690, 4230), forest=(4290, 4490), city=(4530, 4770), sea=(4800, 5060))
ZONES = ["sky", "sea", "city", "forest", "army", "beasts", "crowd", "hoard", "dragon"]      # painted from the rim inwards
Z = {z: [] for z in ZONES}
def polar(r, th): return CC + r * math.sin(th), CC - r * math.cos(th)
def place(z, f, r, th, s, flip=False, tilt=0):
    """Feet toward the hub: r is the radius of the base line, th clockwise from the top."""
    x, y = polar(r + BY[f]["h"] * s / 2, th); Z[z].append(dict(f=f, x=x, y=y, s=s, flip=flip, rot=-math.degrees(th) + tilt, r=r, th=th, tilt=tilt, z=z))
def ring(z, files, r0, r1, h, step, upright=False, maxw=1.8, tilt=0, jit=10, sort=None, over=0, var=.13):
    """Concentric overlapping rows; heads stick out over the row behind."""
    items = []
    for f in files:
        a = BY[f]; t = R.uniform(-tilt, tilt); hh = h * R.uniform(1 - var, 1 + var)
        if upright and a["thin"] < .34:
            t = 90 - a["ang"] + R.uniform(-9, 9); s = min(1.7, hh * 1.3 / math.hypot(a["w"], a["h"])); w = max(34, math.hypot(a["w"], a["h"]) * s * .24)
        else: s = min(1.8, hh / a["h"], maxw * hh / a["w"]); w = a["w"] * s
        items.append([f, s, w, t])
    total = sum(i[2] for i in items) * step; mean_c = 2 * math.pi * ((r0 + r1) / 2 + h * .4); n = max(1, round(total / mean_c))
    base = [r1 + over - h * .9 - k * (r1 + over - h * .9 - r0) / max(1, n - 1) for k in range(n)]; circ = [2 * math.pi * (b + h * .4) for b in base]; q = total / sum(circ)
    if sort:                                                        # each row gets a fair slice of every colour, at the same angle
        items.sort(key=lambda i: sort(BY[i[0]])); lanes = [[] for _ in range(n)]; load = [0.0] * n
        for it in items: k = min(range(n), key=lambda k: load[k] / circ[k]); lanes[k].append(it); load[k] += it[2]
    else:
        lanes = [[] for _ in range(n)]; load = [0.0] * n
        for it in items: k = min(range(n), key=lambda k: load[k] / circ[k]); lanes[k].append(it); load[k] += it[2]
    for b, lane in zip(base, lanes):
        tot = sum(i[2] for i in lane); a0 = 0 if sort else R.uniform(0, 6.28); u = 0
        for f, s, w, t in lane: place(z, f, b + R.uniform(-jit, jit), a0 + 2 * math.pi * (u + w / 2) / tot, s, R.random() < .5, t); u += w
    print(f"{z:8s} {len(files):5d} pieces in {n} rows, overlap {q:.2f}")

# ---- 1. the borders claim the frames, initials, strips, shields and 485 sitters
frames = take(L("ornamental-frame")); initials = take(L("initial-letter")); strips = take(lambda a: a["category"] == "frames" and a["label"] == "decorative-border")
initials += take(lambda a: a["category"] == "frames"); shields = take(L("shield", "coat-of-arms"))
# ---- 2. heroes
drag = grab(HERO["dragon"][0]); sun = grab(HERO["sun"][0]); moon = grab(HERO["moon"][0]); kings = [grab(f) for f in HERO["king"]]
serp = grab(HERO["serpent"][0]); mer = grab(HERO["mermaid"][0])
# ---- 3. the zones
wide = [f for f in frames if BY[f]["w"] > BY[f]["h"] * 1.15]; tall = [f for f in frames if BY[f]["w"] <= BY[f]["h"] * 1.15]
sit_tall = take(lambda a: a["category"] == "people" and .3 < a["w"] / a["h"] < .95 and a["h"] > 200, len(tall))
sit_wide = take(lambda a: a["category"] in ("animals", "creatures") and 1.1 < a["w"] / a["h"] < 2.6 and a["label"] not in ("wing", "feather", "fish", "horse"), len(wide) * 2 // 3)
sit_wide += take(lambda a: a["category"] == "people", len(wide) - len(sit_wide))
sky = take(L("bird", "eagle", "stork", "owl", "wing", "feather", "star", "sun", "moon", "cloud", "angel", "wind-head", "compass-rose", "griffin", "dragon", "halo", "fire"))
sea = take(L("fish", "ship", "waves", "mermaid", "anchor", "net")); city = take(lambda a: a["category"] in ("buildings-ships", "map-markers")); forest = take(lambda a: a["category"] == "nature")
horses = take(L("horse", "saddle", "horse-head", "camel", "elephant")); arms = take(lambda a: a["category"] == "armour-weapons") + take(L("banner"))
crowd = take(lambda a: a["category"] == "people"); beasts = take(lambda a: a["category"] in ("animals", "creatures")); hoard = take(lambda a: a["category"] in ("items", "misc"))
assert not left
fighters, crowd = crowd[:200], crowd[200:] + kings
def hue(a):
    r, g, b = a["rgb"] - a["rgb"].mean() + np.array([0, 0, 10]); return math.atan2(math.sqrt(3) * (g - b), 2 * r - g - b)
# the four corners of heaven
heads = [f for f in sky]; corner = []
for cx, cy in ((0, 0), (SW, 0), (0, SH), (SW, SH)):
    sx, sy = (1 if cx == 0 else -1), (1 if cy == 0 else -1); g = 182
    for i in range(16):
        for j in range(16):
            x, y = cx + sx * (g * .52 + i * g * .97), cy + sy * (g * .52 + j * g * .97)
            if math.hypot(x - CC, y - CC) > 5175 and math.hypot(x - cx - sx * 560, y - cy - sy * 560) > 500: corner.append((x, y))
R.shuffle(corner); gs = len(corner) / len(heads); print("corner seats", len(corner), "for", len(heads))
for i, f in enumerate(heads):
    x, y = corner[i % len(corner)]; a = BY[f]; s = min(1.7, 205 / a["h"], 215 / a["w"]); Z["sky"].append(dict(f=f, x=x + R.uniform(-12, 12), y=y + R.uniform(-12, 12), s=s, flip=R.random() < .5, rot=0, z="sky"))
def hero(z, f, x, y, size): a = BY[f]; Z[z].append(dict(f=f, x=x, y=y, s=size / max(a["w"], a["h"]), flip=False, rot=0, z=z, hero=1))
hero("sky", sun, 560, 560, 900); hero("sky", moon, SW - 560, 560, 880); hero("sky", serp, 570, SH - 560, 900); hero("sky", mer, SW - 560, SH - 560, 880)
ring("sea", sea, *RAD["sea"], 190, .9, maxw=2.1, over=20); ring("city", city, *RAD["city"], 290, .6, over=110); ring("forest", forest, *RAD["forest"], 230, .64, over=60)
ring("army", arms, 3880, 4230, 250, .85, upright=True); ring("army", fighters + horses, 3690, 3930, 270, .68)
ring("beasts", beasts, *RAD["beasts"], 200, .74, maxw=1.6); ring("crowd", crowd, *RAD["crowd"], 265, .62, sort=hue); ring("hoard", hoard, *RAD["hoard"], 150, .78, maxw=1.5, tilt=22, sort=hue)
hero("dragon", drag, CC - 20, CC, 1880)
# shields divide army and forest; border strips ring the hoard and the crowd
for i, f in enumerate(shields): a = BY[f]; place("army", f, 4205, 2 * math.pi * i / len(shields), min(1.8, 170 / a["h"], 190 / a["w"]))
strip_pos = []                                                      # (file, radius, angle, length, thickness)
sl = [(f, max(BY[f]["w"], BY[f]["h"]) / max(1, min(BY[f]["w"], BY[f]["h"]))) for f in strips]; R.shuffle(sl)
half = [[], [], []]; tgt = [1095, 2560, 3385]; ld = [0, 0, 0]
for f, asp in sorted(sl, key=lambda t: -t[1]): k = min(range(3), key=lambda k: ld[k] / tgt[k]); half[k].append((f, min(asp, 14))); ld[k] += min(asp, 14) + 2
for k in range(3):
    R.shuffle(half[k]); tot = sum(a + 2 for _, a in half[k]); u = 0
    for f, a in half[k]: strip_pos.append((f, tgt[k], 2 * math.pi * (u + (a + 2) / 2) / tot, 2 * math.pi * tgt[k] * (a + 2) / tot)); u += a + 2

# ---- is everything visible? quarter-size id buffer, bring buried pieces forward
Q = 4; cache = {}
def thumb(p, mode="RGBA"):
    a = BY[p["f"]]; t = Image.open(ROOT / a["thumb"]).convert("RGBA"); b = a["box"]
    t = t.crop((round(b[0] * t.width), round(b[1] * t.height), round(b[2] * t.width), round(b[3] * t.height))).resize((max(1, round(a["w"] * p["s"] / Q)), max(1, round(a["h"] * p["s"] / Q))))
    if p["flip"]: t = t.transpose(Image.FLIP_LEFT_RIGHT)
    return t.rotate(p["rot"], Image.BILINEAR, expand=True) if p["rot"] else t
def mini(p):
    k = (p["f"], round(p["s"], 4), round(p["rot"], 2))
    if k not in cache: cache[k] = np.asarray(thumb(p).getchannel("A")) > 110
    return cache[k]
_y, _x = np.mgrid[0:SH // Q + 1, 0:SW // Q + 1]; _r = np.hypot(_x * Q - CC, _y * Q - CC); RINGS = np.any([abs(_r - t) < 36 for t in tgt], axis=0)
def check(order):
    buf = np.full((SH // Q + 1, SW // Q + 1), -1, np.int32); areas = []
    for i, p in enumerate(order):
        m = mini(p); areas.append(max(1, int(m.sum()))); X, Y = round(p["x"] / Q - m.shape[1] / 2), round(p["y"] / Q - m.shape[0] / 2)
        l, t = max(0, -X), max(0, -Y); r, b = min(m.shape[1], buf.shape[1] - X), min(m.shape[0], buf.shape[0] - Y)
        if r > l and b > t: buf[Y + t:Y + b, X + l:X + r][m[t:b, l:r]] = i
    buf[RINGS] = -1                                                  # the ring borders are painted over the scene
    return np.bincount(buf[buf >= 0], minlength=len(order)), np.array(areas), (buf < 0).mean()
for it in range(120):
    order = sum((Z[z] for z in ZONES), []); vis, ar, bare = check(order); fr = vis / ar
    bad = [i for i in range(len(order)) if fr[i] < .25 or (vis[i] < 40 and fr[i] < .8)]
    print(f"check {it}: {len(bad)} of {len(order)} buried, bare ground {bare:.1%}")
    if not bad: break
    for i in bad:
        p = order[i]; z = p["z"]; Z[z].remove(p); p["s"] *= .95
        if "r" in p:
            p["th"] += R.uniform(-1, 1) * 70 / max(900, p["r"]); r0, r1 = RAD[z] if not (z == "army") else (3690, 4100)
            p["r"] = min(max(p["r"] + R.uniform(-40, 40), r0), r1 - 60); p["x"], p["y"] = polar(p["r"] + BY[p["f"]]["h"] * p["s"] / 2, p["th"]); p["rot"] = -math.degrees(p["th"]) + p["tilt"]
        elif not p.get("hero"): p["x"] += R.uniform(-60, 60); p["y"] += R.uniform(-60, 60)
        k = len(Z[z])
        Z[z].append(p)
order = sum((Z[z] for z in ZONES), [])
placed = Counter(p["f"] for p in order) + Counter(frames + initials + strips + sit_tall + sit_wide)
assert not bad, f"{len(bad)} still buried"
assert set(placed) == set(BY) and max(placed.values()) == 1, "every cutout exactly once"
print("every cutout placed once:", len(placed), "| least visible share", round(float(min(fr)), 2), "| median", round(float(np.median(fr)), 2), flush=True)
WASH = dict(hoard=((232, 178, 60), .26), army=((170, 60, 50), .10), forest=((90, 150, 80), .16), sea=((90, 150, 190), .14))
if "--plan" in sys.argv:
    buf = Image.new("RGB", (SW // Q, SH // Q), (26, 40, 100)); d = ImageDraw.Draw(buf)
    for r, c in ((5090, (36, 84, 138)), (4785, (22, 30, 70)), (4510, (200, 178, 110)), (4260, (120, 28, 26)), (3670, (34, 66, 48)), (3385, (190, 150, 70)), (2560, (70, 20, 24)), (1095, (214, 170, 70))): d.ellipse([(CC - r) / Q, (CC - r) / Q, (CC + r) / Q, (CC + r) / Q], fill=c)
    for p in order: t = thumb(p); buf.paste(t, (round(p["x"] / Q - t.width / 2), round(p["y"] / Q - t.height / 2)), t)
    buf.resize((1800, 1800), Image.LANCZOS).save(HERE / "plan.jpg", quality=92); sys.exit()
exec((HERE / "everything_render.py").read_text())
