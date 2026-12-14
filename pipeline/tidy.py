#!/usr/bin/env python3
"""Stage 2c - TIDY: second, stricter pass after refine.py.

Run tidy_features.py and frame_edges.py first. Re-names cutouts with a stronger model, and takes
out broken pieces, cut-up animals, scenes, cloth, text and frames that still
contain picture. Nothing is deleted: removed cutouts are linked into
_removed/<reason>/ and listed in work/tidy_removed.jsonl. To bring some back,
put their ids or file names (one per line) in restore.txt and re-run
tidy.py and clean.py.
Reads work/candidates_refined.jsonl, writes work/candidates_tidy.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from collections import Counter

import numpy as np

from common import LABEL_CATEGORY, ROOT, WORK, category_for, output_label, read_jsonl
from tidy_features import MODEL

OUT, REMOVED = WORK / "candidates_tidy.jsonl", WORK / "tidy_removed.jsonl"
BIN = ROOT / "_removed"
EXTRA = {  # label: (category, prompts)
    "hat": ("items", ["a hat", "a cap", "a hood"]), "turban": ("items", ["a turban"]),
    "boot": ("items", ["a shoe", "a boot"]), "robe": ("items", ["an empty robe or tunic"]),
    "pillow": ("items", ["a cushion"]), "belt": ("items", ["a belt with a buckle"]),
    "glove": ("items", ["a glove"]), "club": ("armour-weapons", ["a wooden club"]),
    "scabbard": ("armour-weapons", ["a sword scabbard"]), "surcoat": ("armour-weapons", ["a knight's surcoat"]),
    "armour": ("armour-weapons", ["chain mail armour", "a piece of plate armour"]),
    "column": ("buildings-ships", ["a column"]), "window": ("buildings-ships", ["a window"]),
    "arch": ("buildings-ships", ["an architectural arch"]), "door": ("buildings-ships", ["a door"]),
    "wing": ("animals", ["a bird's wing", "an angel's wing"]), "feather": ("animals", ["a feather"]),
    "horse-head": ("animals", ["a horse's head and neck"]), "animal-head": ("animals", ["an animal's head"]),
    "leaf": ("nature", ["a leaf", "an acanthus leaf"]), "waves": ("nature", ["water waves"]),
    "rock": ("nature", ["rocks"]), "branch": ("nature", ["a branch"]), "fleur-de-lis": ("nature", ["a fleur-de-lis"]),
    "halo": ("items", ["a golden halo"]), "ring": ("items", ["a ring"]), "stool": ("items", ["a stool", "a bench"]),
    "gallows": ("items", ["a gallows", "a wooden crane with a pulley"]), "rope": ("items", ["a rope"]),
    "plate": ("items", ["a round plate or dish"]), "ball": ("items", ["a ball"]), "knife": ("items", ["a kitchen knife"]),
    "game-board": ("items", ["a chess board"]), "astrolabe": ("items", ["an astrolabe"]),
    "initial-letter": ("frames", ["a decorated initial letter", "an illuminated capital letter", "a square gold panel with a letter O filled with leaves", "a square ornamental initial with a trailing tail"]),
    "decorative-border": ("frames", ["an ornamental border strip"]),
    "roundel": ("frames", ["a round medallion with ornament"]),
}
BAD = {
    "text": ["handwritten text", "a page of writing", "a line of calligraphy"],
    "blank": ["a blank piece of parchment", "a stain", "a formless blob", "a barcode label"],
    "body part": ["a human hand", "a human arm", "a human leg", "a bare foot", "a human torso without a head"],
    "cloth": ["a scrap of folded cloth", "folds of drapery", "a torn piece of fabric"],
    "scene": ["a crowded scene with many people", "a battle scene", "a fragment of a painting with buildings and people", "a miniature with several figures under an arch", "a group of people"],
}
BEING = ["a medieval painting of a person", "a man", "a woman", "a saint", "a king", "a knight in armour", "a nude person"]
RIDER = ["a knight riding a horse", "a person riding a horse"]
THIN = {"spear", "staff", "sceptre", "sword", "arrow", "pipe", "quill", "flail", "ladder", "dagger", "scabbard", "club", "rope",
        "spade", "pitchfork", "rake", "mace", "branch", "axe", "candle"}


# Sources that slipped through the date/place filters (first 8 of the id):
# modern books and prints, a postcard, a 1925 painting, Egyptian, Greek, Roman,
# Maya, Chinese and Arabic works.
NOT_MEDIEVAL = set("""d8dff369 2ca5dec2 9518e0f5 99aeb715 6f974b3b 859627fa bd1418f0 3dd92383 f9ce7094
f634889d 47870aa8 fb979fc1 778a30b5 d2dc2bfd df1f3acb 5401d9d1 dfae7902 400d1e67 a4bacd0f d56ad42c""".split())


def wide_gap(c):
    """True if a figure is in two big pieces with more than a belt between them."""
    from PIL import Image
    from scipy import ndimage
    im = Image.open(ROOT / c["file"]).convert("RGBA"); im.thumbnail((512, 512))
    m = np.pad(np.asarray(im)[..., 3] > 127, 20)
    lab, n = ndimage.label(ndimage.binary_dilation(m, iterations=9))
    s = sorted(ndimage.sum(m, lab, range(1, n + 1)), reverse=True)
    return n > 1 and s[1] >= 0.12 * m.sum()


def classes():
    import common
    out = []                                              # (kind, label, prompt)
    skip = set(common.PROMPT_GROUPS["frames"]) | {"armour", "bells", "lance", "boat", "flag", "medallion"}
    for l, c in LABEL_CATEGORY.items():
        if c != "people" and l not in skip:
            out.append(("label", l, ("an " if l[0] in "aeiou" else "a ") + l))
    out += [("label", "lance", "a lance"), ("label", "boat", "a boat"), ("label", "flag", "a flag")]
    for l, (_, ps) in EXTRA.items(): out += [("label", l, p) for p in ps]
    for w, ps in BAD.items(): out += [("bad", w, p) for p in ps]
    out += [("being", "figure", p) for p in BEING] + [("rider", "horse", p) for p in RIDER]
    return out


def text_features(cls):
    cache, key = WORK / "tidy_text.npz", json.dumps(cls)
    if cache.exists():
        z = np.load(cache, allow_pickle=False)
        if str(z["key"]) == key: return z["t"]
    import torch
    from transformers import AutoModel, AutoProcessor
    proc = AutoProcessor.from_pretrained(MODEL)
    model = AutoModel.from_pretrained(MODEL, dtype=torch.float16).to("cuda").eval()
    acc = 0
    with torch.no_grad():
        for tpl in ("{}", "a medieval illustration of {}", "a manuscript drawing of {}, cut out on a plain background"):
            enc = proc(text=[tpl.format(p) for _, _, p in cls], padding="max_length", max_length=64, return_tensors="pt").to("cuda")
            t = model.get_text_features(**enc)
            t = (t if torch.is_tensor(t) else t.pooler_output).float()
            acc = acc + t / t.norm(dim=-1, keepdim=True)
    t = (acc / acc.norm(dim=-1, keepdim=True)).cpu().numpy()
    np.savez(cache, key=key, t=t)
    return t


def decide(c, sh, fr, score, cat):
    """Returns (why removed or None, new label, new category)."""
    old, ocat = c["label"], c["category"]
    parts = sh["parts"] + [0, 0]
    split = parts[1] >= 0.10 or sum(sh["parts"][1:]) >= 0.2    # a gap runs through the object
    best = max(cat, key=lambda l: score[l])
    top = score[best]
    bad = {w: score["!" + w] for w in BAD}
    being, rider = score["!being"], score["!rider"]
    worst = max(bad, key=bad.get)
    if c["src"][:8] in NOT_MEDIEVAL: return "not medieval", old, ocat
    if ocat == "people":
        if parts[1] >= 0.15 and wide_gap(c): return "broken pieces", old, ocat
        return None, old, ocat
    if ocat == "map-markers":
        if max(bad["blank"], bad["text"]) > 0.6: return "blank", old, ocat
        if top >= 0.6 and best in {"crown", "banner", "ship", "castle", "church", "tower", "compass-rose", "tent", "tree"}:
            return None, best, "map-markers"
        return None, old, ocat
    if fr:                                                  # hollow frame (frame_edges.py)
        e = sorted(fr["edge"])
        e, t = (e[-1] + e[-2]) / 2, fr["thick"]
        return (None if t <= 0.075 or e <= (60 if t <= 0.145 else 30) else "frame with picture"), old, ocat
    if old in ("ornamental-frame", "decorative-border"):
        orn = score["decorative-border"] + score["initial-letter"] + score["roundel"] + score["leaf"] + score["vine"] + score["flower"] + score["branch"]
        pic = bad["scene"] + bad["text"] + bad["blank"] + bad["body part"] + being + rider + sum(
            v for l, v in score.items() if cat.get(l) in ("animals", "creatures", "people"))
        if pic > 0.3 or orn < 0.4: return "frame with picture", old, ocat
        return None, "decorative-border", "frames"
    letter = score["initial-letter"] + score["roundel"] * (old == "initial-letter")
    if old == "initial-letter" and (letter >= 0.15 or (letter >= 0.04 and sh["fill"] < 0.45 and bad["text"] > 0.4)):
        return None, old, ocat
    if cat[best] not in ("buildings-ships", "frames") and bad["scene"] >= 0.15 and bad["scene"] + being + rider >= 0.35:
        return "scene", old, ocat
    if rider + score["horse"] + score["horse-head"] + score["saddle"] > 0.5 and best != "saddle":
        if split: return "cut-up animal", old, ocat
        if best == "horse-head" and rider < 0.3: return None, best, "animals"
        return None, "horse", "animals"
    if split and best != "shears" and ocat != "frames": return "broken pieces", old, ocat
    if old == "banner" and worst == "cloth" and score["banner"] >= 0.08: return None, old, ocat
    if bad[worst] > 0.5: return worst, old, ocat
    if being > 0.5: return None, "figure", "people"
    if sum(bad.values()) > 0.6: return worst, old, ocat
    rods = THIN if old in THIN and best in THIN else ()
    if rods and top < 0.6: return None, old, ocat            # rods all look alike: keep the detector's word
    if top >= 0.40: return None, best, cat[best]
    if old != "misc" and score.get(old, 0) >= 0.12: return None, old, ocat
    return None, "misc", "misc"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry", action="store_true", help="write the lists only, don't touch _removed/")
    args = ap.parse_args()
    cs = {c["id"]: c for c in read_jsonl(WORK / "candidates_refined.jsonl")}
    ids = json.loads((WORK / "tidy_ids.json").read_text())
    shapes, emb = json.loads((WORK / "tidy_shape.json").read_text()), np.load(WORK / "tidy_emb.npy")
    frames = json.loads((WORK / "tidy_frames.json").read_text())
    cls = classes(); T = text_features(cls)
    logit = emb @ T.T * 110.0
    P = np.exp(logit - logit.max(1, keepdims=True)); P /= P.sum(1, keepdims=True)
    kinds = {m["id"]: m.get("kind", "manuscript") for m in read_jsonl(ROOT / "raw/meta.jsonl")}
    names = json.loads((WORK / "names.json").read_text()) if (WORK / "names.json").exists() else {}
    rp = ROOT / "restore.txt"
    keep = {l.strip().removesuffix(".png").split("/")[-1] for l in rp.read_text().splitlines() if l.strip()} if rp.exists() else set()
    kept, gone, moves = [], [], Counter()
    for i, p in zip(ids, P):
        c = cs.get(i)
        if c is None: continue
        score, cat = Counter(), {}
        for (k, l, _), v in zip(cls, p):
            if k == "label":
                o = output_label(l) if l in LABEL_CATEGORY else l
                score[o] += float(v)
                cat.setdefault(o, EXTRA[l][0] if l in EXTRA else category_for(l, kinds.get(c["src"], "manuscript")))
            else:
                score["!" + l if k == "bad" else "!" + k] += float(v)
        why, lab, ca = decide(c, shapes[i], frames.get(i), score, cat)
        c["tidy"] = [[l, round(v, 2)] for l, v in score.most_common(3)]
        c["before"] = [c["category"], c["label"]]
        if why and i not in keep and names.get(i, "").split("/")[-1].removesuffix(".png") not in keep:
            gone.append({**c, "why": why}); continue
        if not why:
            if (lab, ca) != (c["label"], c["category"]): moves[f"{c['label']} -> {lab}"] += 1
            c["label"], c["category"] = lab, ca
        kept.append(c)
    OUT.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in kept))
    REMOVED.write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in gone))
    print(f"{len(ids)} -> {len(kept)} kept, {len(gone)} removed {dict(Counter(g['why'] for g in gone).most_common())}")
    print("relabelled", sum(moves.values()), moves.most_common(45))
    print(Counter(c["category"] for c in kept).most_common())
    if args.dry: return
    shutil.rmtree(BIN, ignore_errors=True)                  # only links; originals stay in work/candidates
    for g in gone:
        d = BIN / g["why"].replace(" ", "-"); d.mkdir(parents=True, exist_ok=True)
        try: os.link(ROOT / g["file"], d / (g["id"] + ".png"))
        except OSError: shutil.copy2(ROOT / g["file"], d / (g["id"] + ".png"))


if __name__ == "__main__":
    main()
