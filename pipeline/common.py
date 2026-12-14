"""Shared helpers for the manuscript asset pipeline."""
from __future__ import annotations

import html
import json
import os
import re
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).absolute().parent   # not resolve(): a symlinked sandbox keeps its own outputs
RAW = ROOT / "raw"
WORK = ROOT / "work"                 # intermediate output of extract.py
CANDIDATES = WORK / "candidates"
THUMBS = ROOT / "thumbs"
REJECTED = ROOT / "_rejected"
MANIFEST = ROOT / "manifest.json"
META = RAW / "meta.jsonl"

CATEGORY_DIRS = ["animals", "creatures", "people", "armour-weapons", "items", "nature",
                 "buildings-ships", "frames", "map-markers", "misc"]

# Detection prompts, in groups of <= 10 (Grounding DINO detects worse with
# long prompts; related things in one group compete, which helps labels).
PROMPT_GROUPS = {
    "animals1":  ["horse", "dog", "lion", "bird", "fish", "deer", "boar", "rabbit", "snail", "monkey"],
    "animals2":  ["cat", "bear", "wolf", "fox", "cow", "sheep", "pig", "goat", "owl", "eagle"],
    "animals3":  ["peacock", "swan", "rooster", "snake", "elephant", "camel", "hedgehog", "frog", "stork", "bee"],
    "creatures": ["dragon", "unicorn", "griffin", "mermaid", "centaur", "angel", "devil", "monster"],
    "people":    ["knight", "soldier", "king", "queen", "monk", "bishop", "peasant", "musician", "archer", "woman"],
    "arms":      ["sword", "shield", "helmet", "armour", "spear", "lance", "bow", "crossbow", "axe", "mace"],
    "arms2":     ["dagger", "arrow", "quiver", "banner", "flag", "saddle", "coat of arms", "trumpet"],
    "regalia":   ["crown", "sceptre", "orb", "throne", "cross", "chalice", "censer", "crozier", "altar", "candle"],
    "household": ["cup", "bowl", "jug", "pot", "cauldron", "basket", "chest", "key", "bell", "lamp"],
    "furniture": ["table", "chair", "bed", "scales", "mirror", "wheel", "ladder", "anchor", "barrel", "purse"],
    "tools":     ["hammer", "saw", "sickle", "scythe", "spade", "rake", "pitchfork", "flail", "shears", "anvil"],
    "craft":     ["distaff", "spindle", "loom", "plough", "cart", "quill", "inkpot", "scroll", "book", "net"],
    "music":     ["harp", "lute", "fiddle", "horn", "bagpipe", "drum", "organ", "psaltery", "bells", "pipe"],
    "food":      ["bread", "grapes", "apple", "pomegranate", "melon", "cabbage", "onion", "wheat", "cheese", "wine"],
    "nature":    ["tree", "flower", "plant", "vine", "mountain", "sun", "moon", "star", "cloud", "fire"],
    "buildings": ["ship", "boat", "castle", "tower", "church", "house", "city", "bridge", "gate", "tent"],
    "buildings2": ["windmill", "well", "fountain", "tomb", "ark"],
    "frames":    ["decorative border", "ornamental frame", "initial letter", "medallion"],
    "map":       ["compass rose", "wind head", "city", "castle", "tower", "church", "tent", "ship", "island", "flag"],
}
# Groups also run inside each detected figure, where held objects are larger.
FIGURE_GROUPS = ["arms", "arms2", "regalia", "household", "tools", "music"]
MAP_ONLY_GROUPS = {"map"}

_GROUP_CATEGORY = {
    "animals1": "animals", "animals2": "animals", "animals3": "animals",
    "creatures": "creatures", "people": "people",
    "arms": "armour-weapons", "arms2": "armour-weapons",
    "regalia": "items", "household": "items", "furniture": "items", "tools": "items",
    "craft": "items", "music": "items", "food": "items",
    "nature": "nature", "buildings": "buildings-ships", "buildings2": "buildings-ships",
    "frames": "frames", "map": "map-markers",
}
LABEL_CATEGORY: dict[str, str] = {}
for _g, _labels in PROMPT_GROUPS.items():
    for _l in _labels:
        LABEL_CATEGORY.setdefault(_l, _GROUP_CATEGORY[_g])
for _l in ("banner", "flag", "trumpet"):
    LABEL_CATEGORY[_l] = "items"
for _l in ("compass rose", "wind head", "island"):
    LABEL_CATEGORY[_l] = "map-markers"
LABELS = list(LABEL_CATEGORY.keys())

# On map sources these become map markers instead of their usual category.
MAP_MARKER_LABELS = {"city", "castle", "tower", "church", "tent", "ship", "boat", "island",
                     "flag", "banner", "compass rose", "wind head", "mountain", "tree",
                     "house", "gate", "bridge", "windmill", "fountain", "well"}

# Vague words that Grounding DINO fires on too readily get a higher bar.
LABEL_MIN_SCORE = {k: 0.40 for k in [
    "plant", "flower", "vine", "cloud", "fire", "star", "sun", "moon", "monster", "house",
    "city", "mountain", "wheat", "net", "pipe", "wine", "cheese", "island", "wind head",
    "decorative border", "ornamental frame", "medallion", "cross", "wheel", "table",
    "bed", "chest", "gate", "wall", "bells"]}

ALIASES = {"armor": "armour", "plow": "plough", "ape": "monkey", "flags": "flag",
           "crossbows": "crossbow", "swords": "sword", "shields": "shield"}

# The detector can't tell medieval figure types apart reliably (peasants come
# out as "king", Christ as "woman"), so all people prompts are still used for
# detection but are saved under one label.
PEOPLE_LABEL = "figure"
# Merge labels the detectors can't tell apart (long thin rods all look alike).
OUTPUT_ALIASES = {"flag": "banner", "lance": "spear", "bells": "bell", "boat": "ship",
                  "crozier": "staff", "distaff": "staff", "spindle": "staff"}


def output_label(label: str) -> str:
    """Label used in file names and the manifest."""
    if LABEL_CATEGORY.get(label) == "people":
        return PEOPLE_LABEL
    return OUTPUT_ALIASES.get(label, label).replace(" ", "-")


def category_for(label: str, kind: str = "manuscript") -> str:
    if kind == "map" and label in MAP_MARKER_LABELS:
        return "map-markers"
    return LABEL_CATEGORY[label]


# Crop size rules: (min short side, min long side). Objects are often thin
# (swords, spears) and small; map vignettes are tiny even at 3840px.
SIZE_RULES = {
    "armour-weapons": (40, 120), "items": (40, 120), "nature": (40, 120),
    "map-markers": (32, 80), "frames": (100, 100),
}
SIZE_DEFAULT = (150, 150)

MIN_FREE_GB = 2.0


def check_disk() -> None:
    """Stop cleanly (everything is resumable) before the disk is full."""
    import shutil
    import sys
    free = shutil.disk_usage(ROOT).free / 1e9
    if free < MIN_FREE_GB:
        sys.exit(f"STOPPED: only {free:.1f} GB free on disk. Free some space and run again to resume.")


def slugify(text: str, maxlen: int = 40) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:maxlen].rstrip("-") or "unknown"


def strip_html(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass  # tolerate a truncated last line after a crash
    return out


def append_jsonl(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def log(path: Path, msg: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


# --------------------------------------------------------------------------
# Date parsing. Returns (latest_possible_year, human_readable) or (None, raw).
# We use the *latest* year the artwork could be from, so "1440-1460" is
# rejected (could be after 1450) while "c. 1300" is accepted.
# --------------------------------------------------------------------------
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
        "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10,
        "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14,
        "fifteenth": 15, "sixteenth": 16}
_PARTS = {  # fraction of a century that "Xth part of" ends at
    "first half": 0.5, "1st half": 0.5, "second half": 1.0, "2nd half": 1.0,
    "first quarter": 0.25, "1st quarter": 0.25, "second quarter": 0.5,
    "2nd quarter": 0.5, "third quarter": 0.75, "3rd quarter": 0.75,
    "fourth quarter": 1.0, "4th quarter": 1.0, "last quarter": 1.0,
    "early": 0.34, "mid": 0.67, "middle": 0.67, "late": 1.0, "end": 1.0,
    "beginning": 0.2, "start": 0.2,
}
# Things that look like a year but describe the photo/upload/catalogue.
_NOISE = re.compile(
    r"(uploaded|upload|photograph(ed)?|digiti[sz]ed|scan(ned)?|retrieved|"
    r"accessed|published|edition|facsimile|reproduc\w*|copy|reprint|"
    r"taken)\s*(on|in|:)?\s*[^;,.]*", re.I)


def parse_artwork_date(raw: str) -> tuple[int | None, str]:
    text = strip_html(raw)
    # Commons appends a hidden Wikidata QuickStatements date, e.g.
    # "date QS:P571,+1150-00-00T00:00:00Z/7" (precision 7 = century).
    qs_latest = []
    for m in re.finditer(r"date QS:P\d*,\+(\d{3,4})-\d\d-\d\dT[\d:]+Z/(\d+)", text):
        y, prec = int(m.group(1)), int(m.group(2))
        qs_latest.append(y if prec >= 9 else (y // 10 * 10 + 9 if prec == 8 else
                                               ((y - 1) // 100 + 1) * 100 if prec == 7 else y))
    text = re.sub(r"\s*date QS:\S+", "", text).strip()
    if not text and not qs_latest:
        return None, ""
    t = _NOISE.sub(" ", text).lower()
    t = t.replace("–", "-").replace("—", "-")
    latest: list[int] = []

    # "13th century", "first half of the 14th century", "XIV century", "14th c."
    for m in re.finditer(
            r"((?:first|second|third|fourth|last|1st|2nd|3rd|4th)\s+"
            r"(?:half|quarter)|early|mid|middle|late|end|beginning|start)?"
            r"[\s\-]*(?:of\s+the\s+)?(\d{1,2})\s*(?:st|nd|rd|th)?[\s\-]*"
            r"(?:century|centuries|c\.|cent\.?|jh|siècle|siecle|jahrhundert)",
            t):
        cent = int(m.group(2))
        if not 5 <= cent <= 21:
            continue
        frac = _PARTS.get((m.group(1) or "").strip(), 1.0)
        latest.append(int((cent - 1) * 100 + frac * 100))
    for word, n in _ORD.items():
        for m in re.finditer(rf"{word}[\s\-]+century", t):
            latest.append(n * 100)
    for m in re.finditer(r"\b(x{0,2}(?:ix|iv|v?i{0,3}))\s*(?:th\s*)?(?:century|c\.|siècle|jh)", t):
        roman = m.group(1)
        val = _roman(roman)
        if val and 5 <= val <= 21:
            latest.append(val * 100)

    # explicit years 500-2099; "1320s" -> 1329
    for m in re.finditer(r"(?<!\d)(1[0-9]{3}|[5-9][0-9]{2}|20[0-9]{2})(s)?(?!\d)", t):
        y = int(m.group(1)) + (9 if m.group(2) else 0)
        latest.append(y)
    # "1320-25" short ranges
    for m in re.finditer(r"(?<!\d)(1[0-9])([0-9]{2})\s*-\s*([0-9]{2})(?!\d)", t):
        latest.append(int(m.group(1) + m.group(3)))

    if qs_latest and not latest:
        latest = qs_latest
    if not latest:
        return None, text
    return max(latest), text or f"by {max(latest)}"


def _roman(s: str) -> int | None:
    vals = {"i": 1, "v": 5, "x": 10}
    if not s or any(c not in vals for c in s):
        return None
    total, prev = 0, 0
    for c in reversed(s):
        v = vals[c]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total


def century_of(year: int | None) -> str:
    if not year:
        return "unknown"
    c = (year - 1) // 100 + 1
    suf = "th" if 10 <= c % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(c % 10, "th")
    return f"{c}{suf}"


_FOLIO = re.compile(
    r"\b(?:fol(?:io)?s?\.?|f\.|ff\.|page|p\.|pl\.|plate|scene)\s*"
    r"(\d{1,4}\s*[rv]?(?:\s*-\s*\d{1,4}\s*[rv]?)?)", re.I)
_BARE_FOLIO = re.compile(r"(?<![\w.])(\d{1,3}[rv])(?![\w])", re.I)


def parse_folio(*texts: str) -> str:
    for t in texts:
        if not t:
            continue
        m = _FOLIO.search(t)
        if m:
            f = re.sub(r"\s+", "", m.group(0)).lower().replace("folio", "fol.").replace("fols.", "fol.")
            return re.sub(r"^(fol\.|f\.)", "fol. ", f).replace("  ", " ")
        m = _BARE_FOLIO.search(t)
        if m:
            return "fol. " + m.group(1).lower()
    return ""


def pick_device():
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return "mps"
    return "cpu"
