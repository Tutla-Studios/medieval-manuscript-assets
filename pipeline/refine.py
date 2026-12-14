#!/usr/bin/env python3
"""Stage 2b - REFINE labels and drop junk.

The detectors find objects but often name them wrongly. This looks at every
finished cutout (SigLIP zero-shot), and
  * drops cutouts that are really text, blank parchment or body/cloth scraps,
  * fixes the label when SigLIP clearly prefers another one,
  * labels it "misc" when neither model is convincing,
  * drops repeat cutouts of the same thing on the same page.
People keep the label "figure". Reads work/candidates.jsonl and writes
work/candidates_refined.jsonl, so it can be re-run without re-extracting.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict

import numpy as np
from PIL import Image

from common import (LABEL_CATEGORY, ROOT, WORK, category_for, output_label, read_jsonl)

CANDS = WORK / "candidates.jsonl"
OUT = WORK / "candidates_refined.jsonl"
DROPS = WORK / "refine_dropped.jsonl"
# Things that are common in manuscripts but not in the detection vocabulary.
EXTRA = {"axe": "armour-weapons", "turban": "items", "hat": "items", "boot": "items",
         "robe": "items", "surcoat": "armour-weapons", "elephant": "animals",
         "decorated initial letter": "frames", "ornamental border strip": "frames",
         "column": "buildings-ships", "window": "buildings-ships", "pillow": "items"}
JUNK = {"handwritten text": "text", "a line of calligraphy": "text", "a page of writing": "text",
        "a blank piece of parchment": "blank", "a stain": "blank",
        "a human hand": "body part", "a human arm": "body part", "a human leg": "body part",
        "a human face": "body part", "a scrap of cloth": "cloth"}
BEING = {"figure": "a medieval painting of a person"}
# SigLIP mistakes plain rods and blades for these; the detector is right more often.
BLADES = {"sword", "spear", "dagger"}
BLADE_CONFUSION = {"hammer", "quill", "sickle", "pipe", "spade", "staff", "hat"}
ROD_CONFUSION = {"quill", "sickle", "snake", "hammer"}
FRAMES = {"decorative border", "ornamental frame", "initial letter", "medallion"}


def article(w): return ("an " if w[0] in "aeiou" else "a ") + w


def contain(a, b):
    iw = max(0, min(a[2], b[2]) - max(a[0], b[0])); ih = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    sa, sb = (a[2]-a[0])*(a[3]-a[1]), (b[2]-b[0])*(b[3]-b[1])
    return iw * ih / max(1, min(sa, sb)), min(sa, sb) / max(1, sa, sb)


def classify(cands, model_name, batch=32):
    import torch
    from transformers import AutoModel, AutoProcessor
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    proc = AutoProcessor.from_pretrained(model_name)
    model = AutoModel.from_pretrained(model_name).to(dev).eval()
    labels = [l for l, c in LABEL_CATEGORY.items() if c != "people" and l not in FRAMES]
    labels += [l for l in EXTRA if l not in labels]
    labels += ["decorated initial letter", "ornamental border strip"]
    names = [("label", l) for l in labels] + [("junk", j) for j in JUNK] + [("being", b) for b in BEING]
    texts = [f"a medieval illustration of {article(l)}" for l in labels] + list(JUNK) + list(BEING.values())
    feats = lambda o: o if torch.is_tensor(o) else o.pooler_output
    with torch.no_grad():
        t = feats(model.get_text_features(**proc(text=texts, padding="max_length", return_tensors="pt").to(dev)))
        t = t / t.norm(dim=-1, keepdim=True)
        scale = model.logit_scale.exp()
        out = []
        for i in range(0, len(cands), batch):
            ims = []
            for c in cands[i:i + batch]:
                im = Image.open(ROOT / c["file"]).convert("RGBA")
                s = int(max(im.size) * 1.15)
                bg = Image.new("RGBA", (s, s), (240, 234, 220, 255))
                bg.alpha_composite(im, ((s - im.width) // 2, (s - im.height) // 2))
                ims.append(bg.convert("RGB"))
            v = feats(model.get_image_features(**proc(images=ims, return_tensors="pt").to(dev)))
            v = v / v.norm(dim=-1, keepdim=True)
            out.append((v @ t.T * scale).softmax(-1).float().cpu().numpy())
    return names, np.concatenate(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="google/siglip-base-patch16-384")
    ap.add_argument("--sure", type=float, default=0.35, help="relabel when SigLIP's top label scores this high")
    ap.add_argument("--junk", type=float, default=0.45, help="drop when junk classes add up to this")
    args = ap.parse_args()
    from pathlib import Path
    kinds = {m["id"]: m.get("kind", "manuscript") for m in read_jsonl(ROOT / "raw/meta.jsonl")}
    cands = [c for c in {c["id"]: c for c in read_jsonl(CANDS)}.values() if (ROOT / c["file"]).exists()]
    names, P = classify(cands, args.model)
    kept, dropped, changed = [], [], Counter()
    for c, p in zip(cands, P):
        c["old_label"] = c["label"]
        order = np.argsort(-p)
        c["siglip"] = [[names[k][1], round(float(p[k]), 2)] for k in order[:3]]
        if c["category"] == "people":
            kept.append(c); continue
        if c["category"] == "frames":
            bad = sum(float(p[k]) for k, n in enumerate(names) if n[0] == "junk" and JUNK[n[1]] in ("text", "blank"))
            if bad >= 0.5 and "frame" not in c["label"]:
                dropped.append({**c, "why": "text"})
            else:
                kept.append(c)
            continue
        is_map = kinds.get(c["src"]) == "map"
        a = np.asarray(Image.open(ROOT / c["file"]).convert("RGBA"))[..., 3]
        fill = float((a > 127).mean())
        if is_map and c["label"] == "shield":      # on charts these are city flags
            c["label"], c["category"] = "banner", "map-markers"
        marker = is_map and c["category"] == "map-markers"
        junk = 0.0 if marker else sum(float(p[k]) for k, n in enumerate(names) if n[0] == "junk")
        if junk >= args.junk:
            dropped.append({**c, "why": JUNK[next(names[k][1] for k in order if names[k][0] == "junk")]}); continue
        # merged output labels (staff = crozier/distaff/spindle ...) share their probability
        score, cat = defaultdict(float), {}
        for k, (t, n) in enumerate(names):
            if t != "label": continue
            o = output_label(n) if n in LABEL_CATEGORY else n
            score[o] += float(p[k])
            cat.setdefault(o, category_for(n, kinds.get(c["src"], "manuscript")) if n in LABEL_CATEGORY else EXTRA[n])
        for a, b in (("decorated initial letter", "initial-letter"), ("ornamental border strip", "decorative-border")):
            score[b] = score.pop(a); cat[b] = "frames"
        top = max(score, key=score.get)
        old = c["label"]
        if marker:
            pass                                   # tiny vignettes: trust the detector
        elif old in BLADES and top in BLADE_CONFUSION:
            pass
        elif old == "staff" and top in ROD_CONFUSION:
            c["label"], c["category"] = "misc", "misc"
        elif score[top] >= args.sure:
            c["label"], c["category"] = top, cat[top]
        elif score.get(c["label"], 0) >= 0.10 or (c["category"] == "animals" and c["score"] >= 0.4):
            pass                                   # both models find it plausible
        else:
            c["label"], c["category"] = "misc", "misc"
        if c["label"] == "scroll" and fill > 0.72:
            dropped.append({**c, "why": "text"}); continue   # a block of writing, not a scroll
        changed["same" if c["label"] == c["old_label"] else "misc" if c["label"] == "misc" else "relabelled"] += 1
        kept.append(c)

    by_src = defaultdict(list)
    for c in kept: by_src[c["src"]].append(c)
    final = []
    for cs in by_src.values():
        cs.sort(key=lambda c: -c["score"])
        ok = []
        for c in cs:
            for k in ok:
                if "people" in (c["category"], k["category"]) and c["category"] != k["category"]: continue
                if "ornamental-frame" in (c["label"], k["label"]) and c["label"] != k["label"]: continue
                inter, ratio = contain(c["bbox"], k["bbox"])
                if (c["label"] == k["label"] and inter > 0.75) or (inter > 0.85 and ratio > 0.5):
                    dropped.append({**c, "why": "repeat"}); break
            else: ok.append(c)
        final += ok
    OUT.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in final))
    DROPS.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in dropped))
    print(f"{len(cands)} cutouts -> {len(final)} kept; dropped {dict(Counter(d['why'] for d in dropped))}; labels {dict(changed)}")


if __name__ == "__main__":
    main()
