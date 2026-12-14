#!/usr/bin/env python3
"""manifest.json + thumbnails -> data/library.json, the only data file the site needs.
Run with: python data/prepare.py <pack folder> [people tags .npz]
Needs numpy and Pillow. The result is committed, so the Docker build doesn't run this."""
import colorsys, json, re, sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
from PIL import Image

PACK = Path(sys.argv[1]); OUT = Path(__file__).resolve().parent / "library.json"
GROUND = {"b": (36, 64, 142), "r": (158, 47, 40), "g": (45, 104, 72), "y": (220, 180, 80), "w": (243, 239, 228)}

def looks(a):
    im = np.asarray(Image.open(PACK / a["thumb"]).convert("RGBA")).astype(np.float32)
    px = im[im[..., 3] > 130][:, :3]
    if not len(px): return "grey", "w"
    votes = Counter()
    for r, g, b in px[:: max(1, len(px) // 1500)] / 255:
        h, s, v = colorsys.rgb_to_hsv(r, g, b); h *= 360
        if v < .2: c = "black"
        elif s < .13: c = "white" if v > .82 else "grey"
        elif h < 16 or h >= 335: c = "red" if s > .42 else "pink" if v > .6 else "brown"
        elif h < 42: c = "brown" if v < .62 else "orange" if s > .58 else "beige"
        elif h < 68: c = "gold" if s > .42 else "beige"
        elif h < 165: c = "green"
        elif h < 258: c = "blue"
        else: c = "purple"
        votes[c] += 1
    for c in votes: votes[c] *= {"beige": .45, "grey": .55, "brown": .65, "black": .6, "white": .6}.get(c, 1.35)
    mean = px.mean(0); far = {k: float(np.linalg.norm(mean - np.array(v))) for k, v in GROUND.items()}
    ok = [k for k in "brgy" if far[k] > 95] or [max(far, key=far.get)]
    return votes.most_common(1)[0][0], ok[sum(map(ord, a["file"])) % len(ok)]

def clean_date(a):
    if a["manuscript"] == "Bayeux Tapestry": return "1070s", 1079, "11th"
    d = re.sub(r"(\d+) (st|nd|rd|th)\b", r"\1\2", a["date"])
    d = re.split(r"\s*;\s*facsimile|\s+-\s+Photograph", d)[0].strip()
    d = re.sub(r"\b(\d{3,4})-\d\d-\d\d\b", r"\1", d)
    return d, a["year"], a["century"]

def main():
    A = json.loads((PACK / "manifest.json").read_text())["assets"]
    with ProcessPoolExecutor() as ex: L = list(ex.map(looks, A, chunksize=64))
    tags = [[] for _ in A]
    if len(sys.argv) > 2:
        # image-model guesses; cut-offs were set by eye, kept to the types it gets right
        T = np.load(sys.argv[2]); where = [i for i, a in enumerate(A) if a["category"] == "people"]
        top = dict(king=45, queen=40, knight=180, monk=25, nun=30, bishop=8, angel=10, saint=10, woman=110, musician=45, farmer=40, naked=40, sitting=140, kneeling=25)
        for t, n in top.items():
            for q in np.argsort(-T[t])[:n]: tags[where[q]].append(t)
        for i, a in enumerate(A):
            if a["category"] == "people" and a["manuscript"] == "Royal Armouries Ms. I.33": tags[i] = ["fencer"]
    src, src_ix, out, seen = [], {}, [], set()
    for a, (col, gr), tg in zip(A, L, tags):
        if a["src_id"] not in src_ix:
            d, y, c = clean_date(a); src_ix[a["src_id"]] = len(src)
            src.append(dict(m=a["manuscript"], d=d, y=y, c=c, f=a["folio"], t=re.sub(r"\.(jpe?g|png|tiff?|gif)$", "", a["title"], flags=re.I), by=a["author"], u=a["source_url"], l=a["license"]))
        stem = Path(a["file"]).stem; i = stem if stem not in seen else f"{stem}-{a['category']}"; seen.add(i)
        out.append([i, a["file"], a["label"], a["width"], a["height"], (PACK / a["file"]).stat().st_size, src_ix[a["src_id"]], col, gr, tg])
    assert len({o[0] for o in out}) == len(A)
    OUT.write_text(json.dumps(dict(sources=src, assets=out), ensure_ascii=False, separators=(",", ":")))
    print(len(out), "assets", len(src), "sources", round(OUT.stat().st_size / 1e6, 2), "MB")
    print(Counter(o[7] for o in out), Counter(o[8] for o in out), Counter(s["l"] for s in src))
if __name__ == "__main__": main()
