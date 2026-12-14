# Full-size render of the plan made by make_everything.py (run from there).
import colorsys
t0 = time.time(); GOLD, GOLDL, GOLDD = (212, 166, 62), (250, 224, 140), (150, 104, 34)
def tilef(w, h, scale, octv, seed, div=3):
    r = np.random.default_rng(seed); w, h = w // div + 1, h // div + 1; out = np.zeros((h, w), np.float32); amp = 1.0
    for o in range(octv):
        sc = max(2, scale / div / 2 ** o); g = r.standard_normal((int(h / sc) + 4, int(w / sc) + 4)).astype(np.float32)
        out += amp * np.asarray(Image.fromarray(g).resize((int(g.shape[1] * sc) + 1, int(g.shape[0] * sc) + 1), Image.BICUBIC))[:h, :w]; amp *= .5
    return out / out.std()
def diaper(size, c, c1, c2, l1, l2, line=GOLD):
    """Seamless lozenge pattern, tiled."""
    k = 4; t = Image.new("RGB", (c * k, c * k), c1); d = ImageDraw.Draw(t); m = c * k / 2
    d.polygon([(m, 0), (2 * m, m), (m, 2 * m), (0, m)], fill=c2); q = m * .62
    d.polygon([(m, m - q), (m + q, m), (m, m + q), (m - q, m)], outline=l2, width=k * 2)
    for a, b in ((0, 0), (2 * m, 0), (0, 2 * m), (2 * m, 2 * m)): d.polygon([(a, b - q), (a + q, b), (a, b + q), (a - q, b)], outline=l1, width=k * 2)
    for x, y in ((m, m), (0, 0), (2 * m, 0), (0, 2 * m), (2 * m, 2 * m)):
        for an in range(4): xx, yy = x + m * .2 * math.cos(an * math.pi / 2), y + m * .2 * math.sin(an * math.pi / 2); d.ellipse((xx - m * .11, yy - m * .11, xx + m * .11, yy + m * .11), fill=GOLD)
    for w, cc in ((k * 8, INK), (k * 5, line), (k, GOLDL)):
        for a in ((m, 0, 2 * m, m), (2 * m, m, m, 2 * m), (m, 2 * m, 0, m), (0, m, m, 0)): d.line(a, fill=cc, width=w)
    t = t.resize((c, c), Image.LANCZOS); out = Image.new("RGB", size)
    row = Image.new("RGB", (size[0], c))
    for x in range(0, size[0], c): row.paste(t, (x, 0))
    for y in range(0, size[1], c): out.paste(row, (0, y))
    return out
def disc(im, src, r):
    """Paste colour or pattern inside radius r of the hub (antialiased)."""
    n = 2 * r; m = Image.new("L", (n, n)); ImageDraw.Draw(m).ellipse((1, 1, n - 2, n - 2), fill=255); p = (round(CC - r), round(CC - r))
    if isinstance(src, Image.Image): im.paste(src.crop((p[0], p[1], p[0] + n, p[1] + n)), p, m)
    else: im.paste(src, (p[0], p[1], p[0] + n, p[1] + n), m)
def circ(im, r, w, c): ImageDraw.Draw(im).ellipse((CC - r - w / 2, CC - r - w / 2, CC + r + w / 2, CC + r + w / 2), outline=c, width=round(w))
def goldring(im, r, w=26):
    circ(im, r, w + 12, INK); circ(im, r, w, GOLDD); circ(im, r, w - 6, GOLD); circ(im, r + w * .18, max(3, w * .2), GOLDL)

scene = diaper((SW, SH), 150, (20, 36, 98), (28, 52, 128), (58, 84, 160), (70, 100, 178), line=(176, 138, 58))
d = ImageDraw.Draw(scene)
disc(scene, (30, 78, 130), 5095); d = ImageDraw.Draw(scene)                       # sea with white waves running round the rim
for r in range(4770, 5095, 26):
    pts = [(CC + (r + 7 * math.sin(t * 190 + r)) * math.cos(t), CC + (r + 7 * math.sin(t * 190 + r)) * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 6000)]; d.line(pts, fill=(150, 190, 206), width=4)
disc(scene, diaper((SW, SH), 96, (70, 26, 70), (92, 34, 84), (130, 70, 120), (140, 80, 130), line=(190, 150, 70)), 4785)    # city: dusk
disc(scene, (186, 158, 84), 4510); disc(scene, (122, 26, 26), 4262); disc(scene, (28, 62, 44), 3672)
disc(scene, diaper((SW, SH), 84, (198, 152, 54), (214, 170, 70), (236, 204, 116), (240, 210, 124), line=(150, 104, 34)), 3385)     # crowd: gold leaf
disc(scene, (64, 16, 22), 2560)
disc(scene, diaper((SW, SH), 132, (150, 28, 28), (24, 48, 120), (214, 120, 80), (92, 128, 196)), 1095)
for r in (5095, 4785, 4510, 4262, 3672): goldring(scene, r)
goldring(scene, 985, 20); scene = scene.convert("RGBA"); d = ImageDraw.Draw(scene)
for i in range(64):                                                               # beading inside the hub
    x, y = polar(1030, 2 * math.pi * i / 64); d.ellipse((x - 20, y - 20, x + 20, y + 20), fill=GOLD, outline=INK, width=5); d.ellipse((x - 10, y - 13, x + 1, y - 2), fill=GOLDL)

def grade(im, sat=1.3, con=1.1):
    a = im.getchannel("A"); c = ImageEnhance.Contrast(ImageEnhance.Color(im.convert("RGB")).enhance(sat)).enhance(con); c.putalpha(a); return c
def outline(im, line):
    p = line + 1; a = np.pad(np.asarray(im), ((p, p), (p, p), (0, 0))); m = Image.fromarray(a[..., 3])
    o = m.filter(ImageFilter.MaxFilter(2 * line + 1)).filter(ImageFilter.GaussianBlur(.7)); out = Image.new("RGBA", o.size, INK + (0,)); out.putalpha(o); out.alpha_composite(Image.fromarray(a)); return out
def cut(f):
    im = Image.open(ROOT / f).convert("RGBA"); b = BY[f]["box"]; w, h = im.size
    return im.crop((round(b[0] * w), round(b[1] * h), max(round(b[0] * w) + 1, round(b[2] * w)), max(round(b[1] * h) + 1, round(b[3] * h))))
def tint(im, col, k):
    a = np.asarray(im).astype(np.float32).copy(); lum = a[..., :3] @ np.array([.3, .59, .11], np.float32)
    a[..., :3] = a[..., :3] * (1 - k) + np.clip(lum[..., None] / 150 * np.array(col, np.float32), 0, 255) * k; return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
def prep(p):
    a = BY[p["f"]]; im = cut(p["f"]); im = im.resize((max(2, round(a["w"] * p["s"])), max(2, round(a["h"] * p["s"]))), Image.LANCZOS); im = grade(im)
    z = p["z"]
    if z == "hoard": im = tint(im, (236, 182, 70), .24)
    if z in WASH and z != "hoard": im = tint(im, *WASH[z])
    if z in ("crowd", "hoard"):                                                    # let each piece lean toward the colour it was sorted by
        h = hue(a) / (2 * math.pi) % 1; im = tint(im, [255 * v for v in colorsys.hsv_to_rgb(h, .72, .86)], .30 if z == "crowd" else .20)
    if p["flip"]: im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if p["rot"]: im = im.rotate(p["rot"], Image.BICUBIC, expand=True)
    return outline(im, 5 if p.get("hero") else 2)
def paste(cv, im, x, y):
    X, Y = round(x - im.width / 2), round(y - im.height / 2); l, t = max(0, -X), max(0, -Y); r, b = min(im.width, cv.width - X), min(im.height, cv.height - Y)
    if r > l and b > t: cv.alpha_composite(im.crop((l, t, r, b)), (X + l, Y + t))
with ThreadPoolExecutor(8) as ex:
    for i in range(0, len(order), 96):
        ps = order[i:i + 96]
        for p, im in zip(ps, ex.map(prep, ps)): paste(scene, im, p["x"], p["y"])
print("scene painted", round(time.time() - t0), "s", flush=True)
for r in (1095, 2560, 3385): circ(scene, r, 70, INK); circ(scene, r, 62, GOLD)
for f, r, th, ln in strip_pos:
    im = cut(f)
    if im.height > im.width: im = im.rotate(90, expand=True)
    im = outline(grade(im.resize((max(8, round(ln - 12)), 50), Image.LANCZOS), 1.2), 2).rotate(-math.degrees(th), Image.BICUBIC, expand=True); paste(scene, im, *polar(r, th))

# ---- page: edge, gallery of little framed pictures, band of initials
page = diaper((S, S), 60, (120, 26, 28), (24, 46, 112), (190, 90, 70), (80, 112, 180)).convert("RGBA"); pd = ImageDraw.Draw(page)
pd.rectangle((E - 14, E - 14, S - E + 14, S - E + 14), fill=GOLD, outline=INK, width=6); pd.rectangle((E - 3, E - 3, S - E + 3, S - E + 3), fill=INK)
cells = [(i, j) for j in range(N) for i in range(N) if min(i, j, N - 1 - i, N - 1 - j) < 3]; extra = len(cells) - len(frames); gap = [cells[round((k + .5) * len(cells) / extra)] for k in range(extra)]
grounds = [((140, 28, 28), (212, 120, 84)), ((24, 50, 122), (96, 132, 200)), ((34, 84, 54), (120, 164, 96)), ((204, 160, 62), (246, 216, 130))]
pairs = list(zip(tall, sit_tall)) + list(zip(wide, sit_wide)); R.shuffle(pairs); pi = iter(pairs); spare = []
def cell(args):
    (i, j), pr = args; n = round(C0); g1, g2 = grounds[(i + j) % 4]; c = Image.new("RGBA", (n, n), g1 + (255,)); cd = ImageDraw.Draw(c)
    for k in range(-n, 2 * n, 22): cd.line((k, 0, k + n, n), fill=g2 + (255,), width=1); cd.line((k, n, k + n, 0), fill=g2 + (255,), width=1)
    if pr is None: return (i, j), c
    f, sit = pr; fr = cut(f); k = min((n - 14) / fr.width, (n - 14) / fr.height); fr = grade(fr.resize((max(8, round(fr.width * k)), max(8, round(fr.height * k))), Image.LANCZOS), 1.2)
    a = np.asarray(fr.getchannel("A")) > 127; hh, ww = a.shape; cy, cx = hh // 2, ww // 2; go = lambda v: int(np.argmax(v)) if v.any() else len(v)
    l, r, t, b = cx - go(a[cy, :cx][::-1]), cx + go(a[cy, cx:]), cy - go(a[:cy, cx][::-1]), cy + go(a[cy:, cx])
    h1, h2 = grounds[(i + j + 2) % 4]; ox, oy = (n - ww) // 2, (n - hh) // 2; cd.rectangle((ox + 3, oy + 3, ox + ww - 4, oy + hh - 4), fill=h1 + (255,), outline=INK, width=2)
    for q in range(0, max(ww, hh), 15): cd.point([(ox + q, oy + v) for v in range(q % 30 // 2, hh, 15) if q < ww], fill=h2 + (255,))
    im = cut(sit); q = min((r - l) * .95 / im.width, (b - t) * .96 / im.height); im = outline(grade(im.resize((max(3, round(im.width * q)), max(3, round(im.height * q))), Image.LANCZOS)), 1)
    c.alpha_composite(im, (max(0, ox + (l + r - im.width) // 2), max(0, oy + b - im.height + 2))); c.alpha_composite(fr, (ox, oy)); return (i, j), c
jobs = [(q, None if q in gap else next(pi)) for q in cells]; assert next(pi, None) is None
with ThreadPoolExecutor(8) as ex:
    for (i, j), c in ex.map(cell, jobs):
        x, y = round(E + i * C0), round(E + j * C0); page.paste(c, (x, y)); pd.rectangle((x, y, x + round(C0), y + round(C0)), outline=INK, width=5)
def letter(f, w, h): im = cut(f); k = min(w / im.width, h / im.height, 2.2); return outline(grade(im.resize((max(3, round(im.width * k)), max(3, round(im.height * k))), Image.LANCZOS), 1.2), 2)
for (i, j), f in zip(gap, initials): paste(page, letter(f, 240, 240), E + (i + .5) * C0, E + (j + .5) * C0)
g = round(G)
for o, c in ((0, INK), (6, GOLD), (ST - 6, INK), (ST, (92, 20, 26)), (ST + BAND, INK), (ST + BAND + 6, GOLD), (2 * ST + BAND - 6, INK)): pd.rectangle((g + o, g + o, S - g - o, S - g - o), fill=c)
for o in (ST / 2, ST * 1.5 + BAND):                                                   # beaded gold rules
    a, b = g + o, S - g - o
    for v in np.linspace(a, b, round((b - a) / 46)):
        for x, y in ((v, a), (v, b), (a, v), (b, v)): pd.ellipse((x - 11, y - 11, x + 11, y + 11), fill=(150, 30, 30), outline=INK, width=3); pd.ellipse((x - 6, y - 7, x + 1, y), fill=(238, 160, 130))
rest = initials[len(gap):]; a, b = g + ST + BAND / 2, S - g - ST - BAND / 2; side = b - a
for k, f in enumerate(rest):
    u = (k + .5) / len(rest) * 4; e, v = int(u), 128 + (u % 1) * (side - 128); x, y = [(a + v, a), (b, a + v), (b - v, b), (a, b - v)][e]
    m = 54; pd.rectangle((x - m, y - 70, x + m, y + 70) if e % 2 == 0 else (x - 70, y - m, x + 70, y + m), fill=(26, 50, 120) if k % 2 else (92, 20, 26), outline=GOLD, width=3); paste(page, letter(f, 100 if e % 2 == 0 else 130, 132 if e % 2 == 0 else 100), x, y)
page.paste(scene, (SX0, SY0)); del scene; print("page assembled", round(time.time() - t0), "s", flush=True)

# ---- one aged painted surface, in horizontal slices to save memory
page = page.convert("RGB"); n1, n2, n3, n4 = tilef(S, S, 1300, 5, 1), tilef(S, S, 12, 2, 2), tilef(S, S, 90, 3, 3), tilef(S, S, 600, 3, 4); rng = np.random.default_rng(8)
def up(n, y, h): k = 3; s = n[y // k:(y + h) // k + 1]; return np.asarray(Image.fromarray(s).resize((s.shape[1] * k, s.shape[0] * k), Image.BILINEAR))[:h, :S]
for y in range(0, S, 900):
    h = min(900, S - y); a = np.asarray(page.crop((0, y, S, y + h))).astype(np.float32); rel = nd.gaussian_filter(rng.standard_normal((h, S)).astype(np.float32), 1.3); rel /= rel.std()
    a *= (1 + rel * .02 + up(n2, y, h) * .014 + up(n1, y, h) * .022)[..., None]; cr = (np.exp(-(up(n3, y, h) / .016) ** 2) * (up(n4, y, h) > .4) * .24)[..., None]
    a = a * (1 - cr) + np.array([60, 44, 30], np.float32) * cr; a *= np.array([1.02, .99, .92], np.float32); page.paste(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)), (0, y))
page.save(HERE / "wheel-of-all-things.png"); page.save(HERE / "wheel-of-all-things.jpg", quality=90, subsampling=0)
page.resize((2000, 2000), Image.LANCZOS).save(HERE / "preview-wheel.jpg", quality=92)
cc = [BY[f] for f in BY if BY[f]["license"].startswith("CC BY")]
(HERE / "wheel-credits.txt").write_text("The Wheel of All Things uses these CC BY sources (changes: cut out, recoloured, resized):\n\n" + "\n".join(sorted({f"- {a['title']} - {a['author']} - {a['license']} - {a['source_url']}" for a in cc})) + "\n")
print("done", round(time.time() - t0), "s")
