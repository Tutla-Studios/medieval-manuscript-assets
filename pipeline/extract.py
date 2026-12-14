#!/usr/bin/env python3
"""Stage 2 - DETECT + SEGMENT.

Grounding DINO finds boxes for ~170 prompts (in groups, see common.py), SAM
turns each box into a mask, and every surviving mask is exported as a tight
RGBA crop (4px padding) to work/candidates/{category}/.

Detection runs on the whole page, on overlapping tiles, and a second time
inside every large figure (with the arms / regalia / tools / music prompts) so
held objects get found. Decorative borders are cut out by colour-keying the
parchment instead of SAM (SAM fills a frame's inside).

Resumable: images listed in work/extract_done.txt are skipped.

    python extract.py                     # all images in raw/meta.jsonl
    python extract.py --kinds map         # only map sources
    python extract.py --limit 20          # only the first 20
    python extract.py --redo              # forget progress and start over
"""
from __future__ import annotations

import os
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

import argparse
import math
import shutil
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

from common import (ALIASES, CANDIDATES, FIGURE_GROUPS, LABEL_CATEGORY, LABEL_MIN_SCORE,
                    MAP_ONLY_GROUPS, META, PROMPT_GROUPS, RAW, SIZE_DEFAULT, SIZE_RULES,
                    WORK, append_jsonl, category_for, check_disk, output_label, pick_device, read_jsonl)

Image.MAX_IMAGE_PIXELS = 300_000_000

DONE = WORK / "extract_done.txt"
CANDS = WORK / "candidates.jsonl"
REJECTS = WORK / "extract_rejects.jsonl"
PAD = 4
KEYED_LABELS = {"decorative border", "ornamental frame"}   # colour-keyed, not SAM
FRAME_LABELS = KEYED_LABELS | {"initial letter", "medallion"}
THIN_CATEGORIES = {"armour-weapons", "items", "nature", "map-markers"}


def load_models(device: str, det_name: str, sam_name: str, owl_name: str | None = None):
    import torch
    from transformers import (AutoModelForZeroShotObjectDetection, AutoProcessor, Owlv2ForObjectDetection,
                              Owlv2Processor, SamModel, SamProcessor)
    print(f"Loading {det_name} on {device} ...", flush=True)
    det_proc = AutoProcessor.from_pretrained(det_name)
    det = AutoModelForZeroShotObjectDetection.from_pretrained(det_name).to(device).eval()
    print(f"Loading {sam_name} ...", flush=True)
    sam_proc = SamProcessor.from_pretrained(sam_name)
    sam = SamModel.from_pretrained(sam_name).to(device).eval()
    if owl_name:
        print(f"Loading {owl_name} ...", flush=True)
        OWL["proc"] = Owlv2Processor.from_pretrained(owl_name)
        owl_dtype = torch.float16 if device == "cuda" else torch.float32   # 3 models in 8 GB VRAM
        OWL["model"] = Owlv2ForObjectDetection.from_pretrained(owl_name, dtype=owl_dtype).to(device).eval()
        OWL["dtype"] = owl_dtype
    return det_proc, det, sam_proc, sam


# --------------------------------------------------------------------------
# Objects: Grounding DINO is good with ONE object per prompt ("a sword." 0.76)
# but collapses when 5-10 object names share a prompt. OWLv2 scores every
# query independently in one pass, but mixes up labels (long thin things all
# become "distaff"). So: OWLv2 proposes boxes + its top-2 labels, and DINO
# verifies each with a single-object prompt on the crop.
# --------------------------------------------------------------------------
OWL: dict = {}
FRAME_PROMPTS = {"initial letter": "a decorated initial letter.", "ornamental frame": "an ornamental border."}
DINO_GROUPS = ["animals1", "animals2", "animals3", "creatures", "people"]
OWL_EXCLUDE_CATS = {"people", "animals", "creatures"}
MAP_ONLY_LABELS = {"compass rose", "wind head", "island"}
_TEXT_CACHE: dict = {}


def owl_labels(kind: str) -> list[str]:
    return [l for l, c in LABEL_CATEGORY.items()
            if c not in OWL_EXCLUDE_CATS and (kind == "map" or l not in MAP_ONLY_LABELS)]


def small(im: Image.Image, limit=2048) -> Image.Image:
    """Detector input: the models resize to ~1000-1300px themselves, and their
    processors use many GB on a 75 MP image. Boxes come back relative."""
    f = limit / max(im.size)
    return im if f >= 1 else im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.LANCZOS)


def owl_proposals(crop: Image.Image, labels: list[str], device, thr: float, top_k=2, max_props=30):
    """Boxes (in crop coords) whose best OWLv2 query prob >= thr, with the
    top_k candidate labels each, after class-agnostic NMS."""
    import torch
    proc, model = OWL["proc"], OWL["model"]
    key = tuple(labels)
    inputs = proc(text=[[f"a drawing of a {l}" for l in labels]], images=small(crop), return_tensors="pt").to(device)
    inputs["pixel_values"] = inputs["pixel_values"].to(OWL["dtype"])
    with torch.no_grad():
        out = model(**inputs)
    probs = torch.sigmoid(out.logits[0].float())          # (boxes, queries)
    best, _ = probs.max(dim=1)
    idx = torch.nonzero(best >= thr).flatten()
    if len(idx) == 0:
        return []
    S = max(crop.size)                                     # OWLv2 pads to a square
    boxes = out.pred_boxes[0].float()[idx]                 # cx, cy, w, h (0..1)
    xyxy = torch.stack([boxes[:, 0] - boxes[:, 2] / 2, boxes[:, 1] - boxes[:, 3] / 2,
                        boxes[:, 0] + boxes[:, 2] / 2, boxes[:, 1] + boxes[:, 3] / 2], 1) * S
    props = []
    for j, i in enumerate(idx.tolist()):
        p = probs[i]
        top = torch.topk(p, top_k)
        cands = [(labels[k], float(v)) for v, k in zip(top.values.tolist(), top.indices.tolist()) if v >= thr * 0.6]
        x0, y0, x1, y1 = xyxy[j].tolist()
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(crop.width, x1), min(crop.height, y1)
        if x1 - x0 >= 8 and y1 - y0 >= 8:
            props.append({"box": [x0, y0, x1, y1], "owl": float(best[i]), "cands": cands})
    props.sort(key=lambda d: -d["owl"])
    kept = []
    for d in props:
        if all(box_iou(d["box"], k["box"]) < 0.5 for k in kept):
            kept.append(d)
        if len(kept) >= max_props:
            break
    del out, inputs
    return kept


def dino_verify(img: Image.Image, box, label: str, det_proc, det, device, W, H) -> float:
    """DINO score for a single-object prompt on a crop around `box` (0 if the
    model doesn't put that object where OWLv2 did)."""
    import torch
    x0, y0, x1, y1 = box
    mx, my = max(16, (x1 - x0) * 0.3), max(16, (y1 - y0) * 0.3)
    cx0, cy0 = int(max(0, x0 - mx)), int(max(0, y0 - my))
    cx1, cy1 = int(min(W, x1 + mx)), int(min(H, y1 + my))
    crop = img.crop((cx0, cy0, cx1, cy1))
    inputs = det_proc(images=small(crop), text=f"a {label}.", return_tensors="pt").to(device)
    with torch.no_grad(), autocast(device):
        out = det(**inputs)
    res = det_proc.post_process_grounded_object_detection(
        out, inputs["input_ids"], threshold=0.2, text_threshold=0.2,
        target_sizes=[(crop.height, crop.width)])[0]
    want = [x0 - cx0, y0 - cy0, x1 - cx0, y1 - cy0]
    best = 0.0
    for b, sc in zip(res["boxes"].tolist(), res["scores"].tolist()):
        if box_iou(b, want) >= 0.45:
            best = max(best, float(sc))
    return best


def autocast(device: str):
    """fp16 activations on CUDA so SAM-huge + DINO fit in 8 GB VRAM."""
    import contextlib
    import torch
    if device == "cuda":
        return torch.autocast("cuda", dtype=torch.float16)
    return contextlib.nullcontext()


# --------------------------------------------------------------------------
# label matching: DINO returns the prompt words it matched, e.g. "compass"
# --------------------------------------------------------------------------
def _word_map(group: list[str]) -> dict[str, str]:
    counts = Counter(w for lab in group for w in lab.split())
    m = {}
    for lab in group:
        for w in lab.split():
            if counts[w] == 1 and w not in ("of", "the"):
                m[w] = lab
        m[lab] = lab
    return m


WORD_MAPS = {g: _word_map(labels) for g, labels in PROMPT_GROUPS.items()}


def label_from_phrase(phrase: str, group: str) -> str | None:
    p = phrase.lower().replace(".", " ").strip()
    labels = PROMPT_GROUPS[group]
    for lab in sorted(labels, key=len, reverse=True):     # whole label first
        if lab in p:
            return lab
    wm = WORD_MAPS[group]
    for w in p.split():
        w = ALIASES.get(w, w)
        if w in wm:
            return wm[w]
    return None


def box_iou(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def box_contain(a, b) -> float:
    """Intersection over the smaller box's area."""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return inter / small if small > 0 else 0.0


# --------------------------------------------------------------------------
# detection
# --------------------------------------------------------------------------
def page_views(W: int, H: int, tile: bool, tile_size: int = 1100):
    """Full image plus an overlapping grid of ~tile_size tiles (2x2 for a
    ~1920px page, more for 3840px maps)."""
    views = [(0, 0, W, H)]
    if tile and min(W, H) >= 900:
        nx, ny = max(2, round(W / tile_size)), max(2, round(H / tile_size))
        tw, th = min(W, int(W / nx * 1.3)), min(H, int(H / ny * 1.3))
        for i in range(nx):
            for j in range(ny):
                x = int(i * (W - tw) / (nx - 1))
                y = int(j * (H - th) / (ny - 1))
                views.append((x, y, x + tw, y + th))
    return views


def run_detector(img, view, groups, det_proc, det, device, box_thr, text_thr, W, H, text=None, force=None):
    import torch
    vx0, vy0, vx1, vy1 = view
    crop = img if (vx1 - vx0, vy1 - vy0) == (W, H) else img.crop(view)
    vw, vh = crop.size
    full = (vw, vh) == (W, H)
    out_dets = []
    for g in groups:
        prompt = text or ". ".join(PROMPT_GROUPS[g]) + "."
        inputs = det_proc(images=small(crop), text=prompt, return_tensors="pt").to(device)
        with torch.no_grad(), autocast(device):
            out = det(**inputs)
        res = det_proc.post_process_grounded_object_detection(
            out, inputs["input_ids"], threshold=box_thr, text_threshold=text_thr,
            target_sizes=[(vh, vw)])[0]
        phrases = res.get("text_labels", res.get("labels"))
        for box, score, phrase in zip(res["boxes"].tolist(), res["scores"].tolist(), phrases):
            lab = force or label_from_phrase(str(phrase), g)
            if lab is None or score < (box_thr if force else LABEL_MIN_SCORE.get(lab, box_thr)):
                continue
            x0, y0, x1, y1 = [float(v) for v in box]
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(vw, x1), min(vh, y1)
            if x1 - x0 < 8 or y1 - y0 < 8:
                continue
            # in a tile/figure crop, a box against an inner cut edge is probably partial
            if not full:
                m = 4
                if ((vx0 > 0 and x0 < m) or (vy0 > 0 and y0 < m) or
                        (vx1 < W and x1 > vw - m) or (vy1 < H and y1 > vh - m)):
                    continue
            out_dets.append({"prompt": lab, "score": float(score),
                             "box": [x0 + vx0, y0 + vy0, x1 + vx0, y1 + vy0]})
        del out, inputs
    return out_dets


def nms(dets):
    """Class-agnostic: the same figure is often both "king" and "knight", and
    tiles re-detect what the full page found."""
    dets = sorted(dets, key=lambda d: -d["score"])
    kept = []
    for d in dets:
        dup = False
        for k in kept:
            if box_iou(d["box"], k["box"]) >= 0.6:
                dup = True
                break
            if d["label"] == k["label"] and box_contain(d["box"], k["box"]) > 0.85:
                dup = True
                break
        if not dup:
            kept.append(d)
    return kept


def detect(img, kind, det_proc, det, device, box_thr, text_thr, tile=True, figure_pass=True,
           owl_thr=0.2, verify_thr=0.3):
    import torch
    W, H = img.size
    views = page_views(W, H, tile, tile_size=1400 if kind == "map" else 1100)
    # 1) figures, animals, creatures: DINO prompt groups (works well for these)
    raw = []
    for view in views:
        raw += run_detector(img, view, DINO_GROUPS, det_proc, det, device, box_thr, text_thr, W, H)
    for d in raw:
        d["label"] = output_label(d["prompt"])
        d["category"] = category_for(d["prompt"], kind)
    dets = nms(raw)

    # 1b) borders and initials: one clear prompt each
    frames = []
    if kind != "map":
        for view in views:
            for lab, text in FRAME_PROMPTS.items():
                frames += run_detector(img, view, ["frames"], det_proc, det, device, 0.35, 0.25, W, H,
                                       text=text, force=lab)
        for d in frames:
            d["label"], d["category"] = output_label(d["prompt"]), "frames"
        frames = nms(frames)

    # 2) objects: OWLv2 proposals on page views (+ inside big figures, where
    #    held objects are larger), then DINO verification per proposal
    if device == "cuda":
        torch.cuda.empty_cache()
    labels = owl_labels(kind)
    object_views = list(views)
    if figure_pass:
        figs = [d for d in dets if d["category"] in ("people", "creatures")
                and min(d["box"][2] - d["box"][0], d["box"][3] - d["box"][1]) >= 150]
        figs = sorted(figs, key=lambda d: -(d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]))[:10]
        for f in figs:
            x0, y0, x1, y1 = f["box"]
            mx, my = (x1 - x0) * 0.2, (y1 - y0) * 0.2
            object_views.append((int(max(0, x0 - mx)), int(max(0, y0 - my)),
                                 int(min(W, x1 + mx)), int(min(H, y1 + my)), "figure"))
    props = []
    for v in object_views:
        vx0, vy0, vx1, vy1 = v[:4]
        crop = img if (vx1 - vx0, vy1 - vy0) == (W, H) else img.crop((vx0, vy0, vx1, vy1))
        for p in owl_proposals(crop, labels, device, owl_thr):
            bx0, by0, bx1, by1 = p["box"]
            if (vx1 - vx0, vy1 - vy0) != (W, H):     # partial object at a cut edge
                m = 4
                if ((vx0 > 0 and bx0 < m) or (vy0 > 0 and by0 < m) or
                        (vx1 < W and bx1 > crop.width - m) or (vy1 < H and by1 > crop.height - m)):
                    continue
            p["box"] = [bx0 + vx0, by0 + vy0, bx1 + vx0, by1 + vy0]
            p["held"] = len(v) == 5
            props.append(p)
    props.sort(key=lambda d: -d["owl"])
    uniq = []
    for p in props:
        if all(box_iou(p["box"], k["box"]) < 0.5 for k in uniq):
            uniq.append(p)
    # drop proposals that are really a whole miniature, or a detected figure/animal
    beings = [d["box"] for d in dets]
    def plausible(p):
        bx = p["box"]
        area = (bx[2] - bx[0]) * (bx[3] - bx[1])
        if area > 0.30 * W * H and not any(c[0] in FRAME_LABELS for c in p["cands"]):
            return False
        return all(box_iou(bx, f) < 0.5 for f in beings)
    uniq = [p for p in uniq if plausible(p)]
    objs = []
    for p in uniq[:60]:
        best_lab, best_sc = None, 0.0
        for lab, _ in p["cands"]:
            sc = dino_verify(img, p["box"], lab, det_proc, det, device, W, H)
            if sc > best_sc:
                best_lab, best_sc = lab, sc
        if best_lab and best_sc >= max(verify_thr, LABEL_MIN_SCORE.get(best_lab, 0) - 0.05):
            objs.append({"prompt": best_lab, "score": best_sc, "owl": p["owl"], "box": p["box"],
                         "held": p["held"], "label": output_label(best_lab),
                         "category": category_for(best_lab, kind)})
    if device == "cuda":
        torch.cuda.empty_cache()
    # objects may sit inside figures, so they only compete among themselves
    dets = dets + frames + nms([
        o for o in objs if o["category"] != "frames" or (o["prompt"] in KEYED_LABELS and
        max(o["box"][2] - o["box"][0], o["box"][3] - o["box"][1]) >=
        2.5 * min(o["box"][2] - o["box"][0], o["box"][3] - o["box"][1]))])
    if device == "cuda":
        torch.cuda.empty_cache()
    return dets


# --------------------------------------------------------------------------
# segmentation
# --------------------------------------------------------------------------
def segment(img: Image.Image, boxes, sam_proc, sam, device, batch=16):
    """(soft_mask float32 HxW in [0,1], iou_score) per box. The image is
    encoded once and the embedding reused for every batch of boxes."""
    import torch
    out = []
    if not boxes:
        return out
    base = sam_proc(images=img, return_tensors="pt").to(device)
    with torch.no_grad(), autocast(device):
        emb = sam.get_image_embeddings(base["pixel_values"])
    for i in range(0, len(boxes), batch):
        chunk = boxes[i:i + batch]
        inputs = sam_proc(images=img, input_boxes=[chunk], return_tensors="pt")
        with torch.no_grad(), autocast(device):
            o = sam(image_embeddings=emb, input_boxes=inputs["input_boxes"].to(device),
                    multimask_output=True)
        logits = sam_proc.image_processor.post_process_masks(
            o.pred_masks.float().cpu(), inputs["original_sizes"],
            inputs["reshaped_input_sizes"], binarize=False)[0]  # (N,3,H,W)
        scores = o.iou_scores.float().cpu()[0]  # (N,3)
        for j in range(len(chunk)):
            k = int(scores[j].argmax())
            prob = torch.sigmoid(logits[j, k]).numpy().astype(np.float32)
            out.append((prob, float(scores[j, k])))
        del o, logits, inputs
    del emb, base
    if device == "cuda":
        torch.cuda.empty_cache()
    return out


def segment_local(img, boxes, sam_proc, sam, device, tile=1024):
    """SAM shrinks its input to 1024px, so small objects are segmented from a
    close-up tile. Returns (local soft mask, iou, (x, y) of the tile) per box."""
    W, H = img.size
    groups: dict = {}
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        region = (0, 0, W, H)
        if max(W, H) > 1.3 * tile and max(x1 - x0, y1 - y0) < 0.6 * tile:
            step = tile // 4
            cx, cy = (x0 + x1) / 2 - tile / 2, (y0 + y1) / 2 - tile / 2
            tx = int(min(max(0, round(cx / step) * step), max(0, W - tile)))
            ty = int(min(max(0, round(cy / step) * step), max(0, H - tile)))
            region = (tx, ty, min(W, tx + tile), min(H, ty + tile))
        elif max(W, H) > 3000:      # a full-page mask of a huge map takes many GB
            mx, my = 40 + 0.1 * (x1 - x0), 40 + 0.1 * (y1 - y0)
            region = (int(max(0, x0 - mx)), int(max(0, y0 - my)), int(min(W, x1 + mx)), int(min(H, y1 + my)))
        groups.setdefault(region, []).append(i)
    out = [None] * len(boxes)
    for (rx0, ry0, rx1, ry1), idx in groups.items():
        crop = img.crop((rx0, ry0, rx1, ry1))
        full = crop.size
        # SAM works at 1024px anyway: keep masks of big regions small (RAM), enlarge on use
        f = min(1.0, 1536 / max(full)) if max(W, H) > 3000 else 1.0
        if f < 1:
            crop = crop.resize((max(1, round(full[0] * f)), max(1, round(full[1] * f))), Image.LANCZOS)
        fx, fy = crop.width / full[0], crop.height / full[1]
        local = [[(boxes[i][0] - rx0) * fx, (boxes[i][1] - ry0) * fy,
                  (boxes[i][2] - rx0) * fx, (boxes[i][3] - ry0) * fy] for i in idx]
        for i, (prob, iou) in zip(idx, segment(crop, local, sam_proc, sam, device)):
            out[i] = (prob.astype(np.float16), iou, (rx0, ry0), full)
    return out


def clean_mask(prob: np.ndarray, box, whole=0.04, solid=False) -> np.ndarray | None:
    """Binarise, keep the main object, fill small holes, smooth edges.
    Returns float alpha in [0,1] or None if nothing usable."""
    m = prob > 0.5
    H, W = m.shape
    x0, y0, x1, y1 = box
    mx, my = (x1 - x0) * 0.08, (y1 - y0) * 0.08
    lim = np.zeros_like(m)
    lim[int(max(0, y0 - my)):int(min(H, y1 + my)), int(max(0, x0 - mx)):int(min(W, x1 + mx))] = True
    m &= lim
    if not m.any():
        return None
    lab, n = ndimage.label(m)
    if n > 1:
        sizes = ndimage.sum(m, lab, range(1, n + 1))
        keep = np.flatnonzero(sizes >= max(sizes.max() * whole, 60)) + 1
        big = sizes[keep - 1]
        if len(big) >= 3 and big.max() < 0.6 * big.sum():   # broken / occluded object
            return None
        m = np.isin(lab, keep)
    holes = ndimage.binary_fill_holes(m) & ~m
    if holes.any():
        hl, hn = ndimage.label(holes)
        hs = ndimage.sum(holes, hl, range(1, hn + 1))
        small = np.flatnonzero(hs < (np.inf if solid else m.sum() * 0.003)) + 1
        m |= np.isin(hl, small)
    m = ndimage.binary_opening(m, iterations=1)
    if not m.any():
        return None
    alpha = ndimage.gaussian_filter(m.astype(np.float32), 0.8)
    alpha = np.where(m, np.maximum(alpha, 0.5), alpha * (prob > 0.3))
    return np.clip(alpha * 1.15, 0, 1)


def ornament_map(reg: np.ndarray):
    """(ornament, plain ink) masks: coloured/gold decoration vs. dark writing."""
    mx, mn = reg.max(axis=2), reg.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    bright = reg.mean(axis=2)
    page = (bright > np.percentile(bright, 55)) & (sat < np.percentile(sat, 70))
    bg = np.median(reg[page], axis=0) if page.sum() > 100 else np.median(reg.reshape(-1, 3), axis=0)
    dist = np.sqrt(((reg - bg) ** 2).sum(axis=2))
    bg_sat = (bg.max() - bg.min()) / max(bg.max(), 1e-6)
    orn = ((sat > bg_sat + 0.2) & (dist > 0.16)) | ((dist > 0.15) & (reg[..., 0] > reg[..., 2] + 0.15 + bg[0] - bg[2]) & (bright > 0.4))
    orn = ndimage.binary_opening(orn, iterations=1)
    return orn, (dist > 0.3) & ~orn


def ruled_bands(reg: np.ndarray):
    """Frames are ruled: each band lies between two straight lines running the
    whole side. Returns [(outer, inner)] for top, bottom, left, right or None."""
    h, w = reg.shape[:2]
    def side(a):                                   # a: lines x length x rgb, page edge first
        n = max(12, int(a.shape[0] * 0.22))
        a = ndimage.gaussian_filter1d(a[:n + 4], 1.0, axis=0)
        g = np.abs(np.diff(a, axis=0)).max(axis=2)
        g = ndimage.maximum_filter1d(g, 5, axis=0)[:, int(a.shape[1] * 0.08):int(a.shape[1] * 0.92)]
        cov = (g > 0.055).mean(axis=1)
        lines = [i for i in range(1, len(cov) - 1)
                 if cov[i] > 0.6 and cov[i] >= cov[max(0, i - 4):i + 5].max()]
        return lines if len(lines) >= 2 else None
    t = reg.transpose(1, 0, 2)
    bands = [side(reg), side(reg[::-1]), side(t), side(t[::-1])]
    if any(b is None for b in bands):
        return None
    # a stray line in the picture makes one side too thick: match the thinnest side
    ref = min(b[-1] - b[0] for b in bands)
    bands = [(b[0], min(b[1:], key=lambda v: abs(v - b[0] - ref))) for b in bands]
    thick = [i - o for o, i in bands]
    if min(thick) < max(7, 0.018 * min(h, w)) or max(thick) > 4 * min(thick):
        return None
    return bands


def cut_frame(rgb: np.ndarray, box):
    """Borders are kept solid, parchment and all. A long box becomes a straight
    strip; a squarish one becomes a hollow frame, whose four bands are measured
    from where the ornament stops. Returns (alpha of the box region, (x, y))."""
    H, W, _ = rgb.shape
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    reg = rgb[y0:y1, x0:x1].astype(np.float32) / 255.0
    h, w = reg.shape[:2]
    if min(h, w) < 24:
        return None
    if max(h, w) / min(h, w) < 2.5:
        bands = ruled_bands(reg)
        if bands:
            (to, ti), (bo, bi), (lo, li), (ro, ri) = bands
            alpha = np.zeros((h, w), np.float32)
            alpha[to:h - bo, lo:w - ro] = 1
            alpha[ti + 1:h - bi - 1, li + 1:w - ri - 1] = 0
            return alpha, (x0, y0)
    orn, ink = ornament_map(reg)
    k = max(3, min(h, w) // 60)
    rows = ndimage.uniform_filter1d(orn.mean(axis=1), k)
    cols = ndimage.uniform_filter1d(orn.mean(axis=0), k)
    r, c = np.flatnonzero(rows > 0.25 * rows.max()), np.flatnonzero(cols > 0.25 * cols.max())
    if not len(r) or not len(c):
        return None
    t, b, l, rr = r[0], r[-1] + 1, c[0], c[-1] + 1
    orn, ink = orn[t:b, l:rr], ink[t:b, l:rr]
    h2, w2 = orn.shape
    strip = max(h2, w2) / max(1, min(h2, w2)) >= 2.5
    if min(h2, w2) < 16 or (not strip and ink.mean() > orn.mean()):
        return None
    alpha = np.zeros((h, w), np.float32)
    if max(h2, w2) / min(h2, w2) >= 2.5:
        if orn.mean() < 0.06:          # refine.py drops strips that are really text
            return None
        alpha[t:b, l:rr] = 1
        return alpha, (x0, y0)
    lim_h, lim_w = int(h2 * 0.22), int(w2 * 0.22)
    def band(profile):
        p = ndimage.uniform_filter1d(profile, 3)
        peak = p[:max(8, len(p) // 2)].max()
        if peak < 0.45:
            return None
        start = int(np.argmax(p >= 0.6 * peak))
        low = np.flatnonzero(p[start:] < 0.5 * peak)
        return start + int(low[0]) if len(low) else None
    bands = [band(orn[:lim_h].mean(axis=1)), band(orn[::-1][:lim_h].mean(axis=1)),
             band(orn[:, :lim_w].mean(axis=0)), band(orn[:, ::-1][:, :lim_w].mean(axis=0))]
    if any(v is None or v < 5 for v in bands):
        return None
    bt, bb, bl, br = bands
    alpha[t:b, l:rr] = 1
    alpha[t + bt:b - bb, l + bl:rr - br] = 0
    return alpha, (x0, y0)


def edges_touched(m: np.ndarray, off, W, H, margin=3) -> int:
    """How many edges of the PAGE the mask (a tile at `off`) runs into."""
    ys, xs = np.nonzero(m)
    return (int(ys.min() + off[1] < margin) + int(ys.max() + off[1] >= H - margin) +
            int(xs.min() + off[0] < margin) + int(xs.max() + off[0] >= W - margin))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--kinds", default="", help="only sources of these kinds (manuscript,objects,map,initials)")
    ap.add_argument("--redo", action="store_true", help="delete previous candidates and start over")
    ap.add_argument("--det-model", default="IDEA-Research/grounding-dino-base")
    ap.add_argument("--sam-model", default="facebook/sam-vit-large",
                    help="SAM-HQ (syscv-community/sam-hq-vit-huge) gives noise masks in transformers 5.x")
    ap.add_argument("--box-thr", type=float, default=0.30, help="min detection confidence (figures/animals)")
    ap.add_argument("--owl-model", default="google/owlv2-large-patch14-ensemble")
    ap.add_argument("--owl-thr", type=float, default=0.2, help="min OWLv2 prob for an object proposal")
    ap.add_argument("--verify-thr", type=float, default=0.3, help="min DINO single-prompt score to keep an object")
    ap.add_argument("--text-thr", type=float, default=0.25)
    ap.add_argument("--mask-thr", type=float, default=0.85, help="min SAM predicted IoU")
    ap.add_argument("--max-boxes", type=int, default=120, help="per image, highest scores first")
    ap.add_argument("--no-tiles", action="store_true", help="detect on the full page only")
    ap.add_argument("--ids", default="", help="file with source ids (one per line) to process")
    ap.add_argument("--no-figure-pass", action="store_true", help="skip detection inside figures")
    args = ap.parse_args()

    if args.redo:
        shutil.rmtree(CANDIDATES, ignore_errors=True)
        for p in (DONE, CANDS, REJECTS):
            p.unlink(missing_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)

    metas = [m for m in read_jsonl(META) if (RAW / Path(m["file"]).name).exists()]
    kinds = {k.strip() for k in args.kinds.split(",") if k.strip()}
    if kinds:
        metas = [m for m in metas if m.get("kind", "manuscript") in kinds]
    if args.ids:
        want = Path(args.ids).read_text().split()
        by_id = {m["id"]: m for m in metas}
        metas = [by_id[i] for i in want if i in by_id]
    if args.limit:
        metas = metas[:args.limit]
    done = set(DONE.read_text().split()) if DONE.exists() else set()
    todo = [m for m in metas if m["id"] not in done]
    order = {"map": 0, "initials": 1, "objects": 2}          # new material first
    todo.sort(key=lambda m: order.get(m.get("kind"), 3))
    # an image that killed the process twice is skipped instead of looping
    current = WORK / "extract_current.txt"
    tries = current.read_text().split() if current.exists() else []
    if len(tries) == 2 and int(tries[1]) >= 2:
        print(f"Skipping {tries[0]}: crashed twice")
        append_jsonl(REJECTS, {"src": tries[0], "reason": "crashed twice"})
        with DONE.open("a") as f:
            f.write(tries[0] + "\n")
        todo = [m for m in todo if m["id"] != tries[0]]
        tries = []
    print(f"{len(metas)} source images, {len(todo)} to process")
    if not todo:
        return

    device = pick_device()
    det_proc, det, sam_proc, sam = load_models(device, args.det_model, args.sam_model, args.owl_model)
    t0 = time.time()
    for i, meta in enumerate(todo, 1):
        check_disk()
        n_try = int(tries[1]) + 1 if len(tries) == 2 and tries[0] == meta["id"] else 1
        current.write_text(f"{meta['id']} {n_try}")
        kind = meta.get("kind", "manuscript")
        path = RAW / Path(meta["file"]).name
        try:
            img = Image.open(path)
            img.load()
            img = img.convert("RGB")
        except Exception as e:  # noqa: BLE001
            print(f"  ! cannot open {path.name}: {e}")
            append_jsonl(REJECTS, {"src": meta["id"], "reason": f"unreadable: {e}"})
            with DONE.open("a") as f:
                f.write(meta["id"] + "\n")
            continue
        W, H = img.size
        dets = detect(img, kind, det_proc, det, device, args.box_thr, args.text_thr,
                      tile=not args.no_tiles, figure_pass=not args.no_figure_pass,
                      owl_thr=args.owl_thr, verify_thr=args.verify_thr)
        dets = [d for d in dets if d["category"] == "frames" or (d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]) < 0.85 * W * H]
        dets = dets[:args.max_boxes]
        sam_dets = [d for d in dets if d["prompt"] not in KEYED_LABELS]
        masks = dict(zip(map(id, sam_dets), segment_local(img, [d["box"] for d in sam_dets], sam_proc, sam, device)))
        rgb = np.asarray(img)
        reasons = Counter()
        per_label = Counter()
        n_ok = 0
        for d in dets:
            cat = d["category"]
            why = None
            if d["prompt"] in KEYED_LABELS:
                iou = 1.0
                alpha, off = cut_frame(rgb, d["box"]) or (None, (0, 0))
                if alpha is None:
                    why = "not a clean border"
            else:
                prob, iou, off, full = masks.pop(id(d))
                if iou >= args.mask_thr and prob.shape != (full[1], full[0]):
                    prob = np.asarray(Image.fromarray(prob.astype(np.float32)).resize(full, Image.BILINEAR))
                alpha = None
                if iou < args.mask_thr:
                    why = "low mask confidence"
                else:
                    lb = [d["box"][0] - off[0], d["box"][1] - off[1], d["box"][2] - off[0], d["box"][3] - off[1]]
                    # loose bits next to an object are usually other things
                    alpha = clean_mask(prob, lb, whole=0.25 if cat in THIN_CATEGORIES else 0.04,
                                       solid=cat == "frames")
                    if alpha is None:
                        why = "empty or fragmented mask"
            if not why:
                hard = alpha > 0.5
                bx = d["box"]
                fill = hard.sum() / max(1.0, (bx[2] - bx[0]) * (bx[3] - bx[1]))
                min_fill = 0.04 if cat in THIN_CATEGORIES or cat == "frames" else 0.12
                if not hard.any():
                    why = "empty or fragmented mask"
                elif cat != "frames" and edges_touched(hard, off, W, H) >= 2:
                    why = "touches 2+ image edges"
                elif fill < min_fill:
                    why = "mask too sparse for its box"
            if not why:
                ys, xs = np.nonzero(hard)
                y0, y1 = max(0, ys.min() - PAD), min(alpha.shape[0], ys.max() + 1 + PAD)
                x0, x1 = max(0, xs.min() - PAD), min(alpha.shape[1], xs.max() + 1 + PAD)
                min_short, min_long = SIZE_RULES.get(cat, SIZE_DEFAULT)
                if min(x1 - x0, y1 - y0) < min_short or max(x1 - x0, y1 - y0) < min_long:
                    why = "too small"
            if why:
                reasons[why] += 1
                append_jsonl(REJECTS, {"src": meta["id"], "label": d["label"], "category": cat,
                                       "score": round(d["score"], 3), "mask_score": round(iou, 3),
                                       "reason": why})
                continue
            a = (alpha[y0:y1, x0:x1] * 255).round().astype(np.uint8)
            x0, x1, y0, y1 = x0 + off[0], x1 + off[0], y0 + off[1], y1 + off[1]
            rgba = np.dstack([rgb[y0:y1, x0:x1], a])
            per_label[d["label"]] += 1
            cid = f"{meta['id']}-{d['label']}-{per_label[d['label']]}"
            out = CANDIDATES / cat / f"{cid}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(rgba, "RGBA").save(out, optimize=True)
            append_jsonl(CANDS, {
                "id": cid, "src": meta["id"], "file": str(out.relative_to(WORK.parent)),
                "label": d["label"], "prompt": d["prompt"], "category": cat,
                "score": round(d["score"], 3), "mask_score": round(iou, 3),
                "held": bool(d.get("held")),
                "bbox": [int(x0), int(y0), int(x1), int(y1)],
                "width": int(x1 - x0), "height": int(y1 - y0),
            })
            n_ok += 1
        with DONE.open("a") as f:
            f.write(meta["id"] + "\n")
        el = time.time() - t0
        eta = el / i * (len(todo) - i)
        rs = ", ".join(f"{k}: {v}" for k, v in reasons.most_common())
        print(f"[{i}/{len(todo)}] {meta['root'][:28]:28s} {len(dets):3d} boxes -> {n_ok:3d} kept"
              f"{'  (' + rs + ')' if rs else ''}  {el / i:.1f}s/img  eta {eta / 60:.0f}m", flush=True)

    current.unlink(missing_ok=True)
    total = len(read_jsonl(CANDS))
    print(f"\nDone. {total} candidates in {CANDIDATES.relative_to(WORK.parent)}")


if __name__ == "__main__":
    sys.exit(main())
