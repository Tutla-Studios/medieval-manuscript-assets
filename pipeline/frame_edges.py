#!/usr/bin/env python3
"""For every hollow frame: band thickness and how well its inner edge follows a
drawn line (low = clean frame, high = cut through a picture).
Writes work/tidy_frames.json for tidy.py."""
import json
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from PIL import Image
from scipy import ndimage

from common import ROOT, WORK, read_jsonl


def edges(c):
    im = Image.open(ROOT / c["file"]).convert("RGBA")
    im.thumbnail((900, 900), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32)
    m = a[..., 3] > 127; H, W = m.shape; cy, cx = H // 2, W // 2
    if m[cy - 2:cy + 3, cx - 2:cx + 3].any(): return c["id"], None
    ys, xs = np.nonzero(m)                                  # crop the transparent margin
    a, m = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1], m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    H, W = m.shape
    # hole = the empty rectangle around the centre
    def reach(v): return int(np.argmax(v)) if v.any() else 0     # first opaque pixel walking out
    cy, cx = H // 2, W // 2
    q = lambda vals: int(np.percentile(vals, 50))
    ry, rx = range(int(H * .35), int(H * .65), 3), range(int(W * .35), int(W * .65), 3)
    l = cx - q([reach(m[y, :cx][::-1]) for y in ry]); r = W - cx - q([reach(m[y, cx:]) for y in ry])
    t = cy - q([reach(m[:cy, x][::-1]) for x in rx]); b = H - cy - q([reach(m[cy:, x]) for x in rx])
    rgb = a[..., :3]
    sides = [rgb[t:H - b, :l][:, ::-1], rgb[t:H - b, W - r:], rgb[:t, l:W - r].transpose(1, 0, 2)[:, ::-1],
             rgb[H - b:, l:W - r].transpose(1, 0, 2)]       # length x depth (inner edge first) x rgb
    out = []
    for s in sides:
        if min(s.shape[:2]) < 3: out.append(0.0); continue
        s = s[:, :max(3, min(s.shape[1], 12))]              # a ruled line may wobble by a few px
        s = ndimage.uniform_filter1d(s, 5, axis=0, mode="nearest")
        med = np.median(s, axis=0)                          # typical colour per depth line
        off = np.abs(s - med).mean(axis=2)                  # length x depth
        out.append(float(np.median(off, axis=0).min() + 0.5 * np.percentile(off, 80, axis=0).min()))
    return c["id"], {"band": [l / W, r / W, t / H, b / H], "edge": [round(v, 1) for v in out],
                     "thick": round(max(l, r, t, b) / min(H, W), 3)}


if __name__ == "__main__":
    cs = [c for c in read_jsonl(WORK / "candidates_refined.jsonl") if c["label"] == "ornamental-frame"]
    with ProcessPoolExecutor(6) as ex: res = {k: v for k, v in ex.map(edges, cs, chunksize=8) if v}
    (WORK / "tidy_frames.json").write_text(json.dumps(res))
    print(len(res), "hollow frames of", len(cs))
