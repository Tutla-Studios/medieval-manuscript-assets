#!/usr/bin/env python3
"""Builds the static website into dist/ (standard library only).
    SITE_URL=https://example.org python site/build.py
Every asset, type, source, century and category gets a real HTML page; the search
on the front page is static/app.js working on one JSON file."""
import hashlib, html, json, os, re, shutil, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent; DIST = ROOT / "dist"; STATIC = ROOT / "site/static"
URL = os.environ.get("SITE_URL", "https://medieval.tutla.net").rstrip("/")
REPO = "https://github.com/Tutla-Studios/medieval-manuscript-assets"; NAME = "Tutla Medieval Asset Library"
lib = json.loads((ROOT / "data/library.json").read_text()); SRC = lib["sources"]
e = lambda s: html.escape(str(s), quote=True)

CATS = {  # folder: (title, one-line description)
 "people": ("People", "Kings, knights, monks, musicians, fencers and ordinary people, each cut out as a single figure."),
 "animals": ("Animals", "Horses, birds, lions, dogs, elephants and the rest of the medieval bestiary."),
 "creatures": ("Mythical creatures", "Dragons, griffins, mermaids, centaurs, angels and devils."),
 "armour-weapons": ("Armour and weapons", "Swords, spears, shields, helmets, bows and siege-ready odds and ends."),
 "items": ("Objects", "Crowns, instruments, tools, furniture, clothes and food."),
 "buildings-ships": ("Buildings and ships", "Castles, towers, churches, tents, bridges and ships."),
 "nature": ("Plants and nature", "Trees, leaves, flowers, fruit, rocks, fire and water."),
 "frames": ("Frames and initials", "Hollow ornamental frames, border strips and illuminated letters."),
 "map-markers": ("Map markers", "Small castles, compass roses, wind heads, ships and islands for drawing maps."),
 "misc": ("Miscellaneous", "Pieces that didn't fit a label: fragments, ornaments and curiosities."),
}
SPECIAL = {"figure": "Person", "misc": "Miscellaneous piece", "initial-letter": "Illuminated initial", "decorative-border": "Border strip", "pipe": "Pipe (instrument)"}
TAGS = {"king": "King", "queen": "Queen", "knight": "Knight or soldier", "fencer": "Fencer", "monk": "Monk", "nun": "Veiled woman or nun", "bishop": "Bishop", "angel": "Angel", "saint": "Saint", "musician": "Musician", "farmer": "Farm worker", "woman": "Woman", "naked": "Nude", "sitting": "Seated figure", "kneeling": "Kneeling figure"}
COLOURS = {"red": "#b3352b", "orange": "#d9772b", "gold": "#d9a92f", "green": "#3f7d4e", "blue": "#2f55a8", "purple": "#74468f", "pink": "#d98a94", "brown": "#7b5135", "beige": "#d9c6a0", "white": "#ffffff", "grey": "#8d8d8d", "black": "#1b1b1b"}
NOTES = {
 "Maciejowski Bible": "A picture Bible made in Paris in the mid-13th century, famous for its crowded battle scenes. Also called the Morgan or Crusader Bible.",
 "Codex Manesse": "The great Zürich songbook of the early 14th century, with full-page portraits of the Minnesang poets.",
 "Bayeux Tapestry": "The 11th-century embroidery, nearly 70 metres long, that tells the story of the Norman conquest of England.",
 "Royal Armouries Ms. I.33": "The oldest known European fencing manual, showing sword and buckler combat.",
 "Aberdeen Bestiary": "A richly gilded English bestiary from around 1200.",
 "Catalan Atlas": "A world map drawn in 1375 and attributed to the Majorcan mapmaker Abraham Cresques.",
 "Luttrell Psalter": "An English psalter of the 14th century, loved for its farm scenes and strange marginal creatures.",
 "Codex of the musicians": "Miniatures of musicians from a manuscript of the Cantigas de Santa Maria, made for Alfonso X of Castile.",
 "Hereford Mappa Mundi": "A large medieval world map, made around 1300 and kept in Hereford Cathedral.",
 "Tacuinum sanitatis": "An illustrated health handbook on food, plants and daily life, based on an Arabic text.",
}
LIC = {"Public domain": ("Public domain", "https://creativecommons.org/publicdomain/mark/1.0/"), "CC0": ("CC0", "https://creativecommons.org/publicdomain/zero/1.0/"), "CC BY 4.0": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")}
PIG = {"b": "blue", "r": "red", "g": "green", "y": "gold", "w": "white"}

def slug(s): return re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()).strip("-")[:70].strip("-") or "source-" + hashlib.md5(s.encode()).hexdigest()[:6]
def tname(l): return SPECIAL.get(l, l.replace("-", " ").capitalize())
def plural(s):
    irregular = {"Person": "People", "Fish": "Fish", "Sheep": "Sheep", "Deer": "Deer", "Wolf": "Wolves", "Leaf": "Leaves", "Scarf": "Scarves", "Knife": "Knives", "Coat of arms": "Coats of arms", "Pipe (instrument)": "Pipes", "Armour": "Armour", "Waves": "Waves", "Shears": "Shears", "Scales": "Scales", "Wheat": "Wheat", "Grapes": "Grapes", "Bread": "Bread", "Cheese": "Cheese", "Fire": "Fire"}
    if s in irregular: return irregular[s]
    if re.search(r"(s|x|ch|sh)$", s): return s + "es"
    return s[:-1] + "ies" if re.search(r"[^aeiou]y$", s) else s + "s"

PREVIEW, PREVIEW_KB = 768, 400  # keep in step with view() in static/app.js
class Asset:
    def __init__(a, row):
        a.id, a.file, a.label, a.w, a.h, a.size, a.si, a.colour, a.ground, a.tags = row
        a.s = SRC[a.si]; a.cat = a.file.split("/")[0]; a.type = tname(a.label)
        a.name = TAGS[a.tags[0]] if a.tags else a.type
        a.thumb = f"/thumbs/{a.file[:-4]}.webp"; a.png = f"/files/{a.file}"; a.url = f"/asset/{a.id}/"
        k = min(1, 256 / max(a.w, a.h)); a.tw, a.th = max(1, round(a.w * k)), max(1, round(a.h * k))
        a.where = a.s["m"] + (f", {a.s['f']}" if a.s["f"] else "")
        a.credit = f"{a.where} ({a.s['d']}). {a.s['by']}. {a.s['l']}, via Wikimedia Commons: {a.s['u']}"
        a.alt = f"{a.name} from {a.s['m']}, {a.s['c']} century"
        # big or heavy PNGs are shown as a smaller WebP that docker/assets.sh makes; the PNG stays the download
        k = PREVIEW / max(a.w, a.h); a.preview = max(a.w, a.h) > PREVIEW or round(a.size / 1000) > PREVIEW_KB
        a.view = f"/preview/{a.file[:-4]}.webp" if a.preview else a.png
        a.vw, a.vh = (max(1, round(a.w * k)), max(1, round(a.h * k))) if k < 1 else (a.w, a.h)
ALL = [Asset(r) for r in lib["assets"]]
by = {k: defaultdict(list) for k in ("cat", "label", "m", "c", "si")}
for a in ALL: by["cat"][a.cat].append(a); by["label"][a.label].append(a); by["m"][a.s["m"]].append(a); by["c"][a.s["c"]].append(a); by["si"][a.si].append(a)
MS, used = {}, set()
for m in sorted(by["m"]):
    s = slug(m)
    while s in used: s += "-2"
    used.add(s); MS[m] = s
u_type = lambda l: f"/type/{l}/"; u_ms = lambda m: f"/source/{MS[m]}/"; u_c = lambda c: f"/century/{c}/"; u_cat = lambda c: f"/category/{c}/"
CENT = sorted(by["c"], key=lambda c: int(re.match(r"\d+", c)[0]))
n_ = lambda n: f"{n:,}"; mb = lambda b: f"{b/1e6:.1f} MB" if b >= 1e6 else f"{max(1, round(b/1000))} KB"
def hsize(b): return f"{b/1e9:.1f} GB" if b >= 1e9 else f"{b/1e6:.0f} MB"
TOTAL = sum(a.size for a in ALL); CATSIZE = {c: sum(a.size for a in by["cat"][c]) for c in CATS}

# ---------- static files, named by content so they can be cached for good
shutil.rmtree(DIST, ignore_errors=True); (DIST / "static").mkdir(parents=True)
shutil.copytree(STATIC / "fonts", DIST / "static/fonts"); shutil.copytree(STATIC / "img", DIST / "static/img")
def hashed(name, text): h = hashlib.sha256(text.encode()).hexdigest()[:10]; b, x = name.rsplit(".", 1); (DIST / f"static/{b}.{h}.{x}").write_text(text); return f"/static/{b}.{h}.{x}"
CSS = hashed("site.css", (STATIC / "fonts.css").read_text() + (STATIC / "site.css").read_text())
labels = sorted(by["label"], key=lambda l: -len(by["label"][l])); cats = list(CATS)
DATA = hashed("library.json", json.dumps(dict(
    cats=[[c, CATS[c][0]] for c in cats], labels=[[l, tname(l)] for l in labels], tags=TAGS, colours=COLOURS, lic={k: v[1] for k, v in LIC.items()},
    sources=[[s["m"], s["d"], s["y"], s["c"], s["f"], s["t"], s["by"], s["u"], s["l"]] for s in SRC],
    assets=[[a.id, cats.index(a.cat), labels.index(a.label), a.w, a.h, round(a.size / 1000), a.si, a.colour, a.ground, *([a.tags] if a.tags else [])] for a in ALL]), ensure_ascii=False, separators=(",", ":")))
JS = hashed("app.js", (STATIC / "app.js").read_text()); PJS = hashed("page.js", (STATIC / "page.js").read_text())

# ---------- templates
def ld(*objs): return "".join(f'<script type="application/ld+json">{json.dumps(dict({"@context": "https://schema.org"}, **o), ensure_ascii=False).replace("</", "<\\/")}</script>' for o in objs)
def crumbs(*items):
    items = [("Library", "/")] + list(items)
    nav = '<nav class="crumbs" aria-label="Breadcrumb">' + " <span>/</span> ".join(f'<a href="{u}">{e(t)}</a>' if i < len(items) - 1 else f'<span aria-current="page">{e(t)}</span>' for i, (t, u) in enumerate(items)) + "</nav>"
    return nav, {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": t, "item": URL + u} for i, (t, u) in enumerate(items)]}
BANNER = ("/static/img/share-banner.jpg", 1200, 630, f"{NAME}: the world's largest medieval asset library")
def page(path, title, desc, body, *, data=(), image=BANNER, head="", index=True, cls="", big=True):
    out = DIST / path.strip("/") / "index.html" if path.endswith("/") else DIST / path.strip("/"); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title><meta name="description" content="{e(desc)}">
{f'<link rel="canonical" href="{URL}{path}">' if index else '<meta name="robots" content="noindex, follow">'}
<meta property="og:site_name" content="{NAME}"><meta property="og:type" content="website"><meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}"><meta property="og:url" content="{URL}{path}"><meta property="og:image" content="{URL}{quote(image[0])}"><meta property="og:image:width" content="{image[1]}"><meta property="og:image:height" content="{image[2]}"><meta property="og:image:alt" content="{e(image[3])}">
<meta name="twitter:card" content="{'summary_large_image' if big else 'summary'}"><meta name="twitter:image" content="{URL}{quote(image[0])}"><meta name="twitter:image:alt" content="{e(image[3])}"><meta name="theme-color" content="#1d3173">
<link rel="icon" href="/static/img/icon.png" type="image/png"><link rel="apple-touch-icon" href="/static/img/icon.png">
<link rel="preload" href="/static/fonts/grenzegotisch-400-700-normal-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{CSS}">{head}{ld(*data)}</head>
<body class="{cls}"><a class="skip" href="#main">Skip to content</a>
{body}
<footer class="foot"><div><p><b>{NAME}</b><br>{n_(len(ALL))} cutouts from {n_(len(SRC))} pictures of European art made before 1450.</p>
<nav aria-label="Footer"><a href="/">Search</a><a href="/browse/">Browse everything</a><a href="/downloads/">Downloads</a><a href="/credits/">Credits and licences</a><a href="{REPO}">GitHub</a></nav></div></footer>
</body></html>''')
def bar(): return f'''<header class="bar"><a class="brand" href="/">{NAME}</a><form action="/" role="search"><input type="search" name="q" aria-label="Search the library" placeholder="Search {n_(len(ALL))} cutouts"><button>Search</button></form><nav aria-label="Main"><a href="/browse/">Browse</a><a href="/downloads/">Downloads</a></nav></header>'''
def tile(a, eager=False):
    return f'<li class="tile g-{PIG[a.ground]}"><a href="{a.url}"><img src="{quote(a.thumb)}" width="{a.tw}" height="{a.th}" alt="{e(a.alt)}"{"" if eager else " loading=\"lazy\""} decoding="async"></a><p><b>{e(a.name)}</b><span>{e(a.s["m"])}</span></p><a class="dl" href="{quote(a.png)}" download title="Download PNG, {a.w} × {a.h}" aria-label="Download {e(a.name)} PNG">↓</a></li>'
def tiles(xs, eager=6): return '<ul class="grid">' + "".join(tile(a, i < eager) for i, a in enumerate(xs)) + "</ul>"
def spread(xs, n):
    """n large pieces, taken in turn from different types and pictures; empty frames and scraps last."""
    q = defaultdict(list)
    for a in sorted(xs, key=lambda a: -min(a.w, a.h)): q[a.label, a.si].append(a)
    dull = {"misc": 2, "ornamental-frame": 1, "decorative-border": 1}; turn = Counter(); groups = []
    for k in sorted(q, key=lambda k: -min(q[k][0].w, q[k][0].h)): groups.append((turn[k[0]] + 40 * dull.get(k[0], 0), k)); turn[k[0]] += 1
    out, rounds = [], [q[k] for _, k in sorted(groups, key=lambda g: g[0])]
    while rounds and len(out) < n: out += [r.pop(0) for r in rounds]; rounds = [r for r in rounds if r]
    return out[:n]
def links(pairs): return '<ul class="links">' + "".join(f'<li><a href="{u}">{e(t)}</a> <small>{n_(n)}</small></li>' for t, u, n in pairs) + "</ul>"
smap = []
PER = 96  # tiles per collection page; every cutout is on some page, so each has a plain link
def share(xs):
    """The first cutout big enough for a link preview, else the banner."""
    return next(((a.png, a.w, a.h, a.alt) for a in xs if min(a.w, a.h) >= 200), BANNER)
def pager(path, k, n):
    if n < 2: return ""
    u = lambda i: path if i == 1 else f"{path}{i}/"
    return '<nav class="pages" aria-label="Pages">' + "".join(f'<span aria-current="page">{i}</span>' if i == k else f'<a href="{u(i)}">{i}</a>' for i in range(1, n + 1)) + "</nav>"
def collection(path, h1, title, desc, intro, xs, query, crumb, extra=""):
    order = spread(xs, len(xs)); chunks = [order[i:i + PER] for i in range(0, len(order), PER)]; n = len(chunks); index = len(xs) > 2
    more = f'<p class="more"><a class="btn" href="/?{query}">Search and filter all {n_(len(xs))}</a></p>' if len(xs) > 12 else ""
    for k, show in enumerate(chunks, 1):
        here = path if k == 1 else f"{path}{k}/"
        nav, cl = crumbs(*crumb, *([(f"Page {k}", here)] if k > 1 else []))
        head = f"<h1>{e(h1)}</h1><p class=\"lead\">{intro}</p>{more}" if k == 1 else f'<h1>{e(h1)}, page {k}</h1><p class="lead">Page {k} of {n}: {n_(len(show))} of the {n_(len(xs))} cutouts. <a href="{path}">Back to the first page</a>.</p>'
        smap.append((here, show[:20] if k == 1 else []))
        page(here, title if k == 1 else f"{h1}, page {k} of {n} | {NAME}", desc if k == 1 else f"Page {k} of {n}. {desc}",
             f'''{bar()}<main id="main" class="wrap">{nav}{head}{tiles(show)}{pager(path, k, n)}{extra if k == 1 else ""}</main>''',
             data=[cl, {"@type": "CollectionPage", "name": h1 if k == 1 else f"{h1}, page {k}", "description": desc, "url": URL + here, "isPartOf": {"@type": "WebSite", "name": NAME, "url": URL + "/"}, "mainEntity": {"@type": "ItemList", "numberOfItems": len(xs), "itemListElement": [{"@type": "ListItem", "position": (k - 1) * PER + i + 1, "url": URL + a.url} for i, a in enumerate(show[:30])]}}],
             image=share(show), big=False, index=index)
top = lambda xs, key, f, n=24: [(t, u, c) for (t, u), c in Counter(f(a) for a in xs).most_common(n)]
types_of = lambda xs, n=24: links(top(xs, 0, lambda a: (plural(a.type), u_type(a.label)), n)); ms_of = lambda xs, n=24: links(top(xs, 0, lambda a: (a.s["m"], u_ms(a.s["m"])), n))

# ---------- collections
for c, (t, d) in CATS.items():
    xs = by["cat"][c]
    collection(u_cat(c), f"Medieval {t[0].lower() + t[1:]}", f"Medieval {t.lower()}: {n_(len(xs))} free transparent PNGs | {NAME}", f"{d} {n_(len(xs))} transparent PNG cutouts from manuscripts made before 1450, free to download one by one or as a zip.",
        f'{e(d)} {n_(len(xs))} transparent PNGs. <a href="/download/{c}.zip">Download them all as one zip ({hsize(CATSIZE[c])})</a>.', xs, f"cat={c}", [(t, u_cat(c))], f"<h2>Types</h2>{types_of(xs, 90)}<h2>Where they come from</h2>{ms_of(xs)}")
for l, xs in by["label"].items():
    t, p = tname(l), plural(tname(l)) if l != "figure" else "Figures"; c = Counter(a.cat for a in xs).most_common(1)[0][0]; ms = [m for m, _ in Counter(a.s["m"] for a in xs).most_common(3)]
    collection(u_type(l), f"Medieval {p[0].lower() + p[1:]}", f"Medieval {p.lower()}: {n_(len(xs))} free transparent PNG{'s' if len(xs) > 1 else ''} | {NAME}", f"{n_(len(xs))} medieval {(p if len(xs) > 1 else t).lower()} cut out of real manuscripts, including {ms[0]}. Transparent PNGs, free to download.",
        f"{n_(len(xs))} transparent {'PNGs' if len(xs) > 1 else 'PNG'} cut out of {e(', '.join(ms))}{' and other works' if len({a.s['m'] for a in xs}) > 3 else ''}.", xs, f"type={l}", [(CATS[c][0], u_cat(c)), (p, u_type(l))], f"<h2>Where they come from</h2>{ms_of(xs)}<h2>More in {e(CATS[c][0].lower())}</h2>{types_of(by['cat'][c])}")
for m, xs in by["m"].items():
    ds = Counter(a.s["d"] for a in xs).most_common(1)[0][0]; pics = len({a.si for a in xs})
    collection(u_ms(m), m, f"{m}: {n_(len(xs))} transparent PNG cutout{'s' if len(xs) > 1 else ''} | {NAME}", f"{n_(len(xs))} figures, animals and objects cut out of {m} ({ds}) as transparent PNGs. Free to download, with source links.",
        (e(NOTES[m]) + " " if m in NOTES else "") + f"{n_(len(xs))} {'cutouts' if len(xs) > 1 else 'cutout'} from {n_(pics)} {'pictures' if pics > 1 else 'picture'}, {e(ds)}.", xs, f"src={quote(m)}", [("Sources", "/browse/#sources"), (m, u_ms(m))], f"<h2>What's in it</h2>{types_of(xs, 60)}")
for c in CENT:
    xs = by["c"][c]
    collection(u_c(c), f"Art of the {c} century", f"{c} century manuscript art: {n_(len(xs))} transparent PNGs | {NAME}", f"{n_(len(xs))} transparent PNG cutouts from European manuscripts and art of the {c} century. Free to download.",
        f"{n_(len(xs))} cutouts from works made in the {c} century.", xs, f"century={c}", [("Centuries", "/browse/#centuries"), (f"{c} century", u_c(c))], f"<h2>Sources</h2>{ms_of(xs, 60)}<h2>Types</h2>{types_of(xs, 60)}")

# ---------- one page per asset
# Titles lead with what people search for ("medieval sword PNG") and are unique: pieces that would share
# one get their colour, then a number.
thing = lambda a: "figure" if a.name == "Person" else a.name[0].lower() + a.name[1:]
TITLE = {a.id: f"Medieval {thing(a)} PNG from {a.where}" for a in ALL}
for key in (lambda a: f" ({a.colour})", lambda a: None):
    groups = defaultdict(list)
    for a in ALL: groups[TITLE[a.id]].append(a)
    for t, xs in groups.items():
        if len(xs) < 2: continue
        for i, a in enumerate(sorted(xs, key=lambda a: a.id), 1):
            extra = key(a); TITLE[a.id] = t + extra if extra else (t[:-1] + f", no. {i})" if t.endswith(")") else f"{t} (no. {i})")
for a in ALL:
    others = [b for b in by["si"][a.si] if b is not a][:12]; same = [b for b in spread(by["label"][a.label], 14) if b is not a and b.si != a.si][:12]; s = a.s; ln, lu = LIC[s["l"]]
    ttl = f"{a.name} from {a.where}"; idx = a.label != "misc"; nav, cl = crumbs((CATS[a.cat][0], u_cat(a.cat)), (plural(a.type), u_type(a.label)), (a.name, a.url))
    desc = f"{a.name} cut out of {a.where} ({s['d']}). Free transparent PNG, {a.w} × {a.h} pixels, {ln}."
    rows = [("Type", f'<a href="{u_type(a.label)}">{e(a.type)}</a>'), ("Source", f'<a href="{u_ms(s["m"])}">{e(s["m"])}</a>'), ("Page", e(s["f"])), ("Date", ("" if s["d"] == f"{s['c']} century" else e(s["d"]) + ", ") + f'<a href="{u_c(s["c"])}">{s["c"]} century</a>'), ("Artist", e(s["by"])), ("Size", f"{a.w} × {a.h} px, {mb(a.size)}"), ("Licence", f'<a href="{lu}" rel="license">{ln}</a>' + (". You must give credit." if ln.startswith("CC BY") else ". Credit is welcome, not required.")), ("Original", f'<a href="{e(s["u"])}">{e(s["t"])}</a>')]
    page(a.url, TITLE[a.id], desc, f'''{bar()}<main id="main" class="wrap">{nav}<article class="one"><figure class="stage g-{PIG[a.ground]}"><img src="{quote(a.view)}" width="{a.vw}" height="{a.vh}" alt="{e(a.alt)}" fetchpriority="high"></figure>
<div><h1>{e(ttl)}</h1><p class="acts"><a class="btn gold" href="{quote(a.png)}" download>Download PNG ({mb(a.size)})</a> <button class="btn" data-copy="{e(a.credit)}">Copy credit line</button></p>
<dl>{"".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in rows if v)}</dl>{'<p class="note">The figure type was assigned automatically, so it may be wrong.</p>' if a.tags and a.tags != ["fencer"] else ""}</div></article>
{f"<h2>More from this picture</h2>{tiles(others, 0)}" if others else ""}{f"<h2>More {e(plural(a.type).lower())}</h2>{tiles(same, 0)}" if same else ""}</main><script src="{PJS}" defer></script>''',
        data=[cl, {"@type": "ImageObject", "name": ttl, "description": desc, "contentUrl": URL + quote(a.png), "thumbnailUrl": URL + quote(a.thumb), "url": URL + a.url, "width": a.w, "height": a.h, "encodingFormat": "image/png", "license": lu, "acquireLicensePage": URL + a.url, "creditText": f"{s['m']}, via Wikimedia Commons", "creator": {"@type": "Person" if s["by"] != "Unknown artist" else "Organization", "name": s["by"]}, "copyrightNotice": ln, "isBasedOn": s["u"]}], image=share([a]), index=idx, big=False)
    if idx: smap.append((a.url, [a]))

# ---------- browse, downloads, credits, front page, 404
az = lambda d, f, u: links(sorted(((f(k), u(k), len(v)) for k, v in d.items()), key=lambda t: t[0].lower()))
nav, cl = crumbs(("Browse", "/browse/")); smap.append(("/browse/", []))
page("/browse/", f"Browse all types and sources | {NAME}", f"Every subject and manuscript in the library: {len(by['label'])} types and {len(by['m'])} sources from the 8th to the 15th century.", f'''{bar()}<main id="main" class="wrap">{nav}<h1>Browse everything</h1>
<h2>Categories</h2>{links([(CATS[c][0], u_cat(c), len(by["cat"][c])) for c in CATS])}<h2 id="centuries">Centuries</h2>{links([(f"{c} century", u_c(c), len(by["c"][c])) for c in CENT])}<h2>Types</h2>{az(by["label"], lambda l: plural(tname(l)), u_type)}<h2 id="sources">Manuscripts and other sources</h2>{az(by["m"], str, u_ms)}</main>''', data=[cl])
nav, cl = crumbs(("Downloads", "/downloads/")); smap.append(("/downloads/", []))
page("/downloads/", f"Download all {n_(len(ALL))} medieval PNG cutouts as a zip | {NAME}", f"Get the whole library as one {hsize(TOTAL)} zip, or pick a category. Transparent PNGs of medieval people, animals, weapons, frames and more.", f'''{bar()}<main id="main" class="wrap">{nav}<h1>Downloads</h1><p class="lead">All {n_(len(ALL))} transparent PNGs in their original size, sorted into folders, with a credits file and a JSON index.</p>
<p><a class="btn gold big" href="/download/everything.zip">Download everything ({hsize(TOTAL)} zip)</a></p><p>A slow or unstable connection? The category zips are smaller.</p><h2>By category</h2>
<table class="dls"><thead><tr><th>Category</th><th>Cutouts</th><th>Size</th><th><span class="vh">Download</span></th></tr></thead><tbody>{"".join(f'<tr><td><a href="{u_cat(c)}">{CATS[c][0]}</a></td><td>{n_(len(by["cat"][c]))}</td><td>{hsize(CATSIZE[c])}</td><td><a class="btn" href="/download/{c}.zip">Zip</a></td></tr>' for c in CATS)}</tbody></table>
<h2>Just a few pieces</h2><p>Every cutout has its own download button. To get several at once, tick them in the <a href="/">search</a> and download your selection as a zip.</p><h2>For developers</h2><p>The scripts, the website and the PNGs are on <a href="{REPO}">GitHub</a>.</p></main>''',
     data=[cl, {"@type": "Dataset", "name": "Medieval manuscript cutouts", "description": f"World's largest medieval asset library: {n_(len(ALL))} transparent PNG cutouts from European manuscripts and art made before 1450, with source, date and licence for each image.", "url": URL + "/downloads/", "isAccessibleForFree": True, "creator": {"@type": "Organization", "name": "Tutla Studios", "url": "https://github.com/Tutla-Studios"}, "license": LIC["Public domain"][1], "temporalCoverage": "0700/1450", "spatialCoverage": {"@type": "Place", "name": "Europe"}, "keywords": ["medieval", "illuminated manuscripts", "transparent PNG", "bestiary", "clip art"], "distribution": [{"@type": "DataDownload", "encodingFormat": "application/zip", "contentUrl": URL + "/download/everything.zip"}]}])
nav, cl = crumbs(("Credits and licences", "/credits/")); smap.append(("/credits/", [])); lc = Counter(a.s["l"] for a in ALL)
rows = "".join(f'<h3><a href="{u_ms(m)}">{e(m)}</a></h3><ul>' + "".join(f'<li><a href="{e(SRC[i]["u"])}">{e(SRC[i]["t"])}</a>. {e(SRC[i]["by"])}, {e(SRC[i]["d"])}. {e(SRC[i]["l"])}.</li>' for i in sorted({a.si for a in by["m"][m]})) + "</ul>" for m in sorted(by["m"], key=str.lower))
ccby = sorted({a.si for a in ALL if a.s["l"].startswith("CC BY")})
page("/credits/", f"Credits and licences | {NAME}", "Where every cutout comes from, who made it, and what you can do with it. Public domain, CC0 and CC BY sources from Wikimedia Commons.", f'''{bar()}<main id="main" class="wrap text">{nav}<h1>Credits and licences</h1>
<p class="lead">You can use these images for anything, including commercial work. Only {lc["CC BY 4.0"]} of them require credit.</p>
<ul><li><b>Public domain</b>: {n_(lc["Public domain"])} cutouts. No conditions.</li><li><b>CC0</b>: {n_(lc["CC0"])} cutouts. No conditions.</li><li><b>CC BY 4.0</b>: {lc["CC BY 4.0"]} cutouts, all from {" and ".join(f'<a href="{e(SRC[i]["u"])}">{e(SRC[i]["t"])}</a>' for i in ccby)}. Name the source and the licence when you use them. <a href="/?lic=CC+BY+4.0">See which ones</a>.</li></ul>
<p>Licences are taken from each file's page on Wikimedia Commons. Every cutout page links to its original and has a credit line you can copy. The cutouts, their names and their types were made automatically, so expect a few mistakes.</p><h2>All sources</h2>{rows}</main>''', data=[cl])

PARADE = [("snail-der-naturen-bloeme-kb-ka-16-1", 62), ("rooster-bl-stowe-ms-17-1", 80), ("elephant-bestiary-royal-ms-12-c-xix-1", 104), ("figure-codex-of-the-musicians-4", 122), ("lion-a-lion-and-a-winged-dragon-1", 92), ("figure-jagiellonian-ms-germ-quart-16-gl-1", 128), ("camel-adam-naming-the-animals-2", 118), ("griffin-antiphonarium-benedictinum-totiu-1", 112), ("figure-codex-manesse-24", 128), ("deer-a-stag-before-a-dragon-like-snak-1", 112), ("castle-arms-and-armour-in-medieval-mini-4", 150)]
ID = {a.id: a for a in ALL}
def walker(i, h): a = ID[i]; return f'<a href="{a.url}" tabindex="-1"><img src="{quote(a.thumb)}" width="{round(h * a.w / a.h)}" height="{h}" alt="" style="--h:{h}"></a>'
first = spread([a for a in ALL if a.label not in ("misc", "ornamental-frame")], 400); first = sorted(first, key=lambda a: hashlib.md5(a.id.encode()).hexdigest())[:60]
home_desc = f"World's largest medieval asset library: {n_(len(ALL))} free transparent PNGs of knights, dragons, weapons, castles and frames, cut from real manuscripts."
smap.insert(0, ("/", first[:20]))
page("/", f"World's Largest Medieval Asset Library: {n_(len(ALL))} Free PNGs | Tutla", home_desc, f'''<header class="hero"><div class="hero-in"><h1>{NAME}</h1><p>World's largest medieval asset library: {n_(len(ALL))} people, beasts, weapons and ornaments cut out of real medieval manuscripts. Transparent PNGs, free to use.</p>
<form id="search" action="/" role="search"><input id="q" type="search" name="q" list="sugg" autocomplete="off" aria-label="Search the library" placeholder="Try dragon, crown or Codex Manesse"><datalist id="sugg"></datalist><button>Search</button></form>
<p class="hero-links"><a class="btn gold" href="/download/everything.zip">Download everything ({hsize(TOTAL)} zip)</a> <a href="/downloads/">Other downloads</a> <a href="/browse/">Browse the index</a></p></div><div class="parade" aria-hidden="true">{"".join(walker(*w) for w in PARADE)}</div></header>
<main id="main" class="app"><aside id="filters" aria-label="Filters"><div class="fhead"><h2>Filters</h2><button id="fclose" class="btn">Show results</button></div><div id="facets"><noscript><p>Search and filters need JavaScript. You can still <a href="/browse/">browse everything</a>.</p>{links([(CATS[c][0], u_cat(c), len(by["cat"][c])) for c in CATS])}</noscript></div></aside>
<section class="results" aria-label="Results"><div class="tools"><p id="count" role="status"><b>{n_(len(ALL))}</b> cutouts</p><button id="fopen" class="btn">Filters</button>
<label>Sort <select id="sort"><option value="">Best match</option><option value="big">Largest first</option><option value="old">Oldest first</option><option value="new">Newest first</option><option value="name">By type</option><option value="mix">Shuffle</option></select></label>
<label>Background <select id="bg"><option value="">Painted</option><option value="white">White</option><option value="black">Black</option><option value="check">Checkerboard</option></select></label></div>
<div id="chips"></div><div id="grid">{tiles(first, 12)}</div><p id="empty" hidden></p><p class="more"><button id="more" class="btn" hidden>Show more</button></p></section></main>
<div id="tray" hidden><p><b id="tn">0</b> selected <small id="ts"></small></p><button id="tzip" class="btn gold">Download zip</button><button id="tshow" class="btn">Show</button><button id="tclear" class="btn">Clear</button></div>
<dialog id="view" aria-label="Cutout details"></dialog>''', data=[{"@type": "WebSite", "name": NAME, "url": URL + "/", "description": home_desc, "potentialAction": {"@type": "SearchAction", "target": {"@type": "EntryPoint", "urlTemplate": URL + "/?q={search_term_string}"}, "query-input": "required name=search_term_string"}}],
     head=f'<link rel="preload" href="{DATA}" as="fetch" crossorigin><script src="{JS}" data-lib="{DATA}" defer></script>', cls="home")
page("/404.html", f"Page not found | {NAME}", "This page doesn't exist.", f'{bar()}<main id="main" class="wrap"><h1>This page is missing</h1><p class="lead">The link may be old or mistyped. Try the search above, or <a href="/browse/">browse the index</a>.</p></main>', index=False)
page("/packing.html", f"The zip is being prepared | {NAME}", "The full download is being prepared.", f'{bar()}<main id="main" class="wrap"><h1>The big zip isn\'t ready yet</h1><p class="lead">The server is still putting it together after an update. Try again in a few minutes, or get the <a href="/downloads/">category zips</a>, which work now.</p></main>', index=False)

xs = lambda s: html.escape(s, quote=True); parts = [smap[i:i + 5000] for i in range(0, len(smap), 5000)]
for i, p in enumerate(parts, 1):
    (DIST / f"sitemap-{i}.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n' + "\n".join(f"<url><loc>{xs(URL + u)}</loc>{''.join(f'<image:image><image:loc>{xs(URL + quote(a.png))}</image:loc></image:image>' for a in im)}</url>" for u, im in p) + "\n</urlset>\n")
(DIST / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<sitemap><loc>{URL}/sitemap-{i}.xml</loc></sitemap>" for i in range(1, len(parts) + 1)) + "</sitemapindex>\n")
(DIST / "robots.txt").write_text(f"User-agent: *\nDisallow: /download/\n\nSitemap: {URL}/sitemap.xml\n")
(ROOT / "previews.txt").write_text("".join(f"{a.file} {a.vw} {a.vh}\n" for a in ALL if a.preview))
print(len(smap), "pages in the sitemap,", sum(1 for _ in DIST.rglob("*.html")), "HTML files")
