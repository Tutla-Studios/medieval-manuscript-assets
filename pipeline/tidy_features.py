#!/usr/bin/env python3
"""Features for tidy.py: an image embedding (SigLIP2 so400m) and shape measures
per cutout. Writes work/tidy_emb.npy + work/tidy_shape.json. Resumable."""
import json
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy import ndimage

from common import ROOT, WORK, read_jsonl

MODEL = "google/siglip2-so400m-patch14-384"
PARTS = WORK / "tidy_parts"


def shape(c):
    im = Image.open(ROOT / c["file"]).convert("RGBA")
    im.thumbnail((512, 512))
    a = np.asarray(im).astype(np.float32)
    m = a[..., 3] > 127
    H, W = m.shape
    out = {"fill": float(m.mean())}
    lab, n = ndimage.label(ndimage.binary_dilation(m, iterations=2))
    s = sorted((ndimage.sum(m, lab, range(1, n + 1)) / max(1, m.sum())).tolist(), reverse=True) if n else [0]
    out["parts"] = [round(v, 3) for v in s[:4]]
    rgb = a[..., :3]
    px = rgb[m]
    out["sat"] = float((px.max(1) - px.min(1)).mean()) if len(px) else 0.0
    return c["id"], out


def prep(c):
    im = Image.open(ROOT / c["file"]).convert("RGBA")
    im.thumbnail((768, 768))
    s = int(max(im.size) * 1.12)
    bg = Image.new("RGBA", (s, s), (240, 234, 220, 255))
    bg.alpha_composite(im, ((s - im.width) // 2, (s - im.height) // 2))
    return bg.convert("RGB")


def main():
    cs = read_jsonl(WORK / "candidates_refined.jsonl")
    (WORK / "tidy_ids.json").write_text(json.dumps([c["id"] for c in cs]))
    with ProcessPoolExecutor(6) as ex:
        sh = dict(ex.map(shape, cs, chunksize=40))
    (WORK / "tidy_shape.json").write_text(json.dumps(sh))
    print("shapes done", len(sh), flush=True)
    import torch
    from transformers import AutoModel, AutoProcessor
    proc = AutoProcessor.from_pretrained(MODEL)
    model = AutoModel.from_pretrained(MODEL, dtype=torch.float16).to("cuda").eval()
    print("scale", model.logit_scale.exp().item(), "bias", model.logit_bias.item(), flush=True)
    PARTS.mkdir(exist_ok=True)
    B = 320
    with ThreadPoolExecutor(6) as ex, torch.no_grad():
        for i in range(0, len(cs), B):
            p = PARTS / f"{i}.npy"
            if p.exists(): continue
            vs = []
            for j in range(i, min(i + B, len(cs)), 16):
                px = proc(images=list(ex.map(prep, cs[j:min(j + 16, i + B)])), return_tensors="pt")["pixel_values"]
                v = model.get_image_features(pixel_values=px.to("cuda", torch.float16))
                v = (v if torch.is_tensor(v) else v.pooler_output).float()
                vs.append((v / v.norm(dim=-1, keepdim=True)).cpu().numpy())
            np.save(p, np.concatenate(vs))
            print(min(i + B, len(cs)), "/", len(cs), flush=True)
    np.save(WORK / "tidy_emb.npy", np.concatenate([np.load(PARTS / f"{i}.npy") for i in range(0, len(cs), B)]))
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
