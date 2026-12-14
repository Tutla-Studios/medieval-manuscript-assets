#!/usr/bin/env python3
"""Stage 3 - CLEAN (+ stage 4 REVIEW).

    python clean.py                  # dedupe, name, thumbnail, manifest.json, CREDITS.md
    python clean.py --apply-rejects  # move everything in rejects.txt to _rejected/

Asset names are stable across runs (work/names.json), and anything that was
rejected stays rejected (_rejected/rejected.jsonl), so re-running is safe.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image

from common import (CATEGORY_DIRS, MANIFEST, META, REJECTED, ROOT, THUMBS, WORK,
                    append_jsonl, century_of, read_jsonl, slugify)

CANDS = WORK / "candidates.jsonl"
REFINED = WORK / "candidates_refined.jsonl"   # written by refine.py; used when present
TIDY = WORK / "candidates_tidy.jsonl"         # written by tidy.py; used when present
NAMES = WORK / "names.json"
REJECT_DB = REJECTED / "rejected.jsonl"
REJECTS_TXT = ROOT / "rejects.txt"
CREDITS = ROOT / "CREDITS.md"
THUMB = 256
HASH_DIST = 8   # max Hamming distance (of 64+64 bits) to call two crops duplicates


def flatten(img: Image.Image) -> Image.Image:
    """Composite RGBA over neutral grey so hashing ignores the alpha box."""
    bg = Image.new("RGBA", img.size, (128, 128, 128, 255))
    return Image.alpha_composite(bg, img.convert("RGBA")).convert("RGB")


def hashes(path: Path) -> tuple[np.ndarray, int]:
    im = Image.open(path)
    flat = flatten(im)
    h = imagehash.phash(flat).hash.flatten().tolist() + imagehash.dhash(flat).hash.flatten().tolist()
    return np.array(h, dtype=bool), im.size[0] * im.size[1]


def dedupe(cands: list[dict]) -> tuple[list[dict], list[tuple[str, str]]]:
    if not cands:
        return [], []
    H, areas = [], []
    for c in cands:
        h, a = hashes(ROOT / c["file"])
        H.append(h)
        areas.append(a)
    H = np.stack(H)
    order = np.argsort(-np.array(areas))  # larger first -> they win
    kept_idx: list[int] = []
    dropped = []
    for i in order:
        if kept_idx:
            d = (H[kept_idx] != H[i]).sum(axis=1)
            j = int(d.argmin())
            # similar aspect ratio guards against hash collisions on simple shapes
            ci, ck = cands[i], cands[kept_idx[j]]
            ar = (ci["width"] / ci["height"]) / (ck["width"] / ck["height"])
            if d[j] <= HASH_DIST and 0.8 < ar < 1.25:
                dropped.append((ci["id"], ck["id"]))
                continue
        kept_idx.append(int(i))
    keep = set(kept_idx)
    return [c for k, c in enumerate(cands) if k in keep], dropped


def load_rejected() -> set[str]:
    return {r["cand"] for r in read_jsonl(REJECT_DB)}


def assign_names(cands: list[dict], metas: dict) -> dict[str, str]:
    names: dict[str, str] = json.loads(NAMES.read_text()) if NAMES.exists() else {}
    old_names = WORK / "renamed.json"                      # old file name -> new one; old names are never reused
    renamed = json.loads(old_names.read_text()) if old_names.exists() else {}
    used = set(names.values()) | set(renamed)
    counters: dict[str, int] = defaultdict(int)
    for c in sorted(cands, key=lambda c: (c["category"], c["label"], metas[c["src"]]["manuscript"], c["id"])):
        if names.get(c["id"], "").startswith(f"{c['category']}/{c['label']}-"):
            continue                                   # new or relabelled cutouts get a new name
        ms = slugify(metas[c["src"]]["manuscript"], 32)
        stem = f"{c['category']}/{c['label']}-{ms}"
        n = counters[stem] + 1
        while f"{stem}-{n}.png" in used:
            n += 1
        counters[stem] = n
        if c["id"] in names:
            for k, v in renamed.items():
                if v == names[c["id"]]: renamed[k] = f"{stem}-{n}.png"
            renamed[names[c["id"]]] = f"{stem}-{n}.png"
        names[c["id"]] = f"{stem}-{n}.png"
        used.add(names[c["id"]])
    NAMES.write_text(json.dumps(names, indent=0, sort_keys=True))
    old_names.write_text(json.dumps(renamed))
    return names


def make_thumb(src: Path, dst: Path) -> None:
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return
    im = Image.open(src).convert("RGBA")
    im.thumbnail((THUMB, THUMB), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, "WEBP", quality=88, method=5)


def write_credits(entries: list[dict], metas: dict) -> None:
    by_ms: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for e in entries:
        by_ms[e["manuscript"]][e["source_url"]].append(e)
    lines = ["# Credits", "",
             "All assets are cut out of images of European artworks made before 1450, "
             "taken from Wikimedia Commons. Every source file is in the public domain or under "
             "CC0 / CC BY. CC BY sources require the attribution shown below.", "",
             f"{len(entries)} assets from {sum(len(v) for v in by_ms.values())} source images "
             f"in {len(by_ms)} manuscripts/works.", ""]
    for ms in sorted(by_ms):
        srcs = by_ms[ms]
        lines += [f"## {ms}", ""]
        for url in sorted(srcs):
            es = srcs[url]
            e0 = es[0]
            title = metas[e0["src_id"]]["title"]
            lines.append(f"- **{title}** ({e0['date']}) - {e0['author']}. {e0['license']}. <{url}>  ")
            lines.append("  Assets: " + ", ".join(f"`{e['file']}`" for e in sorted(es, key=lambda e: e["file"])))
        lines.append("")
    CREDITS.write_text("\n".join(lines), encoding="utf-8")


def build(args) -> None:
    metas = {m["id"]: m for m in read_jsonl(META)}
    rejected = load_rejected()
    cands = [c for c in read_jsonl(next((p for p in (TIDY, REFINED) if p.exists()), CANDS))
             if c["src"] in metas and c["id"] not in rejected and (ROOT / c["file"]).exists()]
    # A crop may be listed twice if extract was interrupted mid-image.
    cands = list({c["id"]: c for c in cands}.values())
    print(f"{len(cands)} candidates ({len(rejected)} previously rejected)")

    kept, dropped = dedupe(cands)
    print(f"Dedup: {len(dropped)} near-duplicates removed, {len(kept)} kept")
    (WORK / "dedup_dropped.json").write_text(json.dumps(dropped, indent=1))

    names = assign_names(kept, metas)
    keep_files = set()
    entries = []
    for c in sorted(kept, key=lambda c: names[c["id"]]):
        m = metas[c["src"]]
        rel = names[c["id"]]
        dst = ROOT / rel
        src = ROOT / c["file"]
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.unlink(missing_ok=True)
            try:
                os.link(src, dst)          # same file, no extra disk space
            except OSError:
                shutil.copy2(src, dst)
        thumb_rel = "thumbs/" + rel[:-4] + ".webp"
        make_thumb(dst, ROOT / thumb_rel)
        keep_files.add(rel)
        keep_files.add(thumb_rel)
        entries.append({
            "id": Path(rel).stem,
            "file": rel,
            "thumb": thumb_rel,
            "category": c["category"],
            "label": c["label"],
            "width": c["width"],
            "height": c["height"],
            "manuscript": m["manuscript"],
            "date": m["date"],
            "year": m.get("year_latest"),
            "century": century_of(m.get("year_latest")),
            "folio": m.get("folio", ""),
            "title": m["title"],
            "author": m["author"],
            "source_url": m["source_url"],
            "license": m["license"],
            "credit": m["credit"],
            "detection_score": c["score"],
            "mask_score": c["mask_score"],
            "src_id": c["src"],
            "candidate_id": c["id"],
        })

    # remove outputs from earlier runs that are no longer part of the pack
    stale = 0
    for d in CATEGORY_DIRS:
        for p in list((ROOT / d).glob("*.png")) + list((THUMBS / d).glob("*.webp")):
            if str(p.relative_to(ROOT)) not in keep_files:
                p.unlink()
                stale += 1
    if stale:
        print(f"Removed {stale} stale files from an earlier run")

    MANIFEST.write_text(json.dumps({"generated_by": "clean.py", "count": len(entries),
                                    "renamed": json.loads((WORK / "renamed.json").read_text()),
                                    "assets": entries}, indent=1, ensure_ascii=False), encoding="utf-8")
    write_credits(entries, metas)
    summarize(entries, len(cands))


def summarize(entries: list[dict], n_cands: int | None = None) -> None:
    if n_cands is not None:
        print(f"\nCandidates: {n_cands}   Kept: {len(entries)}")
    print("\nBy category:")
    for k, v in Counter(e["category"] for e in entries).most_common():
        print(f"  {k:18s} {v}")
    print("\nBy manuscript:")
    for k, v in Counter(e["manuscript"] for e in entries).most_common():
        print(f"  {k[:48]:48s} {v}")
    print(f"\nWrote {MANIFEST.name}, {CREDITS.name}")


def apply_rejects() -> None:
    if not REJECTS_TXT.exists():
        print("No rejects.txt found.")
        return
    want = []
    for line in REJECTS_TXT.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip().lstrip("./")
        if line:
            want.append(line)
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    by_key = {}
    for e in data["assets"]:
        by_key[e["file"]] = e
        by_key[e["id"]] = e
        by_key[Path(e["file"]).name] = e
    metas = {m["id"]: m for m in read_jsonl(META)}
    gone, missing = [], []
    renamed = {k.removesuffix(".png"): v for k, v in data.get("renamed", {}).items()}
    for w in want:
        w = renamed.get(w.removesuffix(".png"), w)
        e = by_key.get(w) or by_key.get(w.removesuffix(".png"))
        if not e:
            missing.append(w)
            continue
        if e in gone:
            continue
        src = ROOT / e["file"]
        dst = REJECTED / e["file"]
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(src, dst)
        (ROOT / e["thumb"]).unlink(missing_ok=True)
        append_jsonl(REJECT_DB, {"cand": e["candidate_id"], "file": e["file"]})
        gone.append(e)
    ids = {id(e) for e in gone}
    data["assets"] = [e for e in data["assets"] if id(e) not in ids]
    data["count"] = len(data["assets"])
    MANIFEST.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    write_credits(data["assets"], metas)
    print(f"Moved {len(gone)} assets to _rejected/; manifest now has {data['count']}.")
    if missing:
        print(f"{len(missing)} lines in rejects.txt matched nothing (already applied?):")
        for m in missing[:20]:
            print("  ", m)
    summarize(data["assets"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply-rejects", action="store_true")
    args = ap.parse_args()
    if args.apply_rejects:
        apply_rejects()
    else:
        build(args)


if __name__ == "__main__":
    sys.exit(main())
