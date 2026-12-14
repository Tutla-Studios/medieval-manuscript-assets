#!/usr/bin/env python3
"""Stage 1 - FETCH.

Crawl Wikimedia Commons categories (depth 2), keep public-domain / CC0 / CC BY
files whose artwork date is before 1450, download ~1920px versions to raw/
and write metadata to raw/meta.jsonl.

Resumable: category listings are cached in raw/cache/, already-downloaded
files are skipped.

    python fetch.py --limit 20            # test run: 20 images spread over sources
    python fetch.py --per-root 120        # full run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote

import requests

from common import (META, RAW, append_jsonl, parse_artwork_date, parse_folio,
                    read_jsonl, slugify, strip_html)

API = "https://commons.wikimedia.org/w/api.php"
CACHE = RAW / "cache"
SKIPPED_LOG = RAW / "skipped.log"
FAILED_LOG = RAW / "failed.log"
THUMB_WIDTH = 1920          # a Wikimedia standard thumbnail step, ~2000px
MIN_SHORT_SIDE = 500        # smaller rarely yields usable 150px+ crops
MAX_YEAR = 1449             # artwork must be before 1450
DOWNLOAD_INTERVAL = 3.0     # seconds between image downloads

CONTACT = os.environ.get("WIKIMEDIA_CONTACT", "").strip()
USER_AGENT = ("ManuscriptAssetPack/1.0 (local tool that collects public-domain "
              "medieval manuscript images for personal design use"
              + (f"; {CONTACT}" if CONTACT else "") + ") python-requests/"
              + requests.__version__)

# (display name, Commons category candidates, is_specific_manuscript, kind)
# The first candidate that exists is used. Category redirects are followed.
# kind: "manuscript" (figures, animals, ...), "objects" (sources rich in arms,
# tools, instruments, household things), "map" (medieval maps: downloaded at
# 3840px for the small vignettes -> map markers), "initials" (frames).
ROOTS = [
    ("Aberdeen Bestiary", ["Aberdeen Bestiary"], True, "manuscript"),
    ("Maciejowski Bible", ["Maciejowski Bible", "Morgan Bible"], True, "manuscript"),
    ("Codex Manesse", ["Codex Manesse"], True, "manuscript"),
    ("Luttrell Psalter", ["Luttrell Psalter", "Luttrell Psalter (British Library, Add MS 42130)"], True, "manuscript"),
    ("Bayeux Tapestry", ["Bayeux Tapestry"], True, "manuscript"),
    ("Medieval marginalia", ["Medieval marginalia", "Marginalia in medieval manuscripts",
                             "Marginalia in illuminated manuscripts", "Drolleries"], False, "manuscript"),
    ("13th-century illuminated manuscripts", ["Illuminated manuscripts of the 13th century",
                                              "13th-century illuminated manuscripts"], False, "manuscript"),
    ("14th-century illuminated manuscripts", ["Illuminated manuscripts of the 14th century",
                                              "14th-century illuminated manuscripts"], False, "manuscript"),
    # --- arms, armour, tools, instruments, household objects
    ("Royal Armouries Ms. I.33", ["Royal Armouries Ms. I.33"], True, "objects"),
    ("Arms and armour in medieval miniature", ["Arms and armour in medieval miniature"], False, "objects"),
    ("Medieval weapons in art", ["Medieval weapons in art"], False, "objects"),
    ("Shields in art", ["Shields in art"], False, "objects"),
    ("Tools in art", ["Tools in art"], False, "objects"),
    ("Tacuinum sanitatis", ["Tacuinum sanitatis"], False, "objects"),
    ("Codex of the musicians", ["Codex of the musicians"], True, "objects"),
    ("Holkham Bible Picture Book", ["Holkham Bible",
                                    "The Holkham Bible Picture Book (c.1320-1330) - BL Add MS 47682"], True, "objects"),
    ("Queen Mary Psalter", ["Queen Mary Psalter (1310-1320) - BL Royal MS 2 B VII", "Queen Mary Psalter"], True, "objects"),
    ("Smithfield Decretals", ["Smithfield Decretals (Decretals of Gregory IX) (c.1340) - BL Royal MS 10 E IV"], True, "objects"),
    ("Romance of Alexander (MS Bodley 264)", ["Bodleian Library, MS Bodley 264"], True, "objects"),
    ("Bestiaries", ["Bestiaries"], False, "objects"),
    # --- maps -> map markers
    ("Hereford Mappa Mundi", ["Hereford Mappa Mundi"], True, "map"),
    ("Catalan Atlas", ["Catalan Atlas"], True, "map"),
    ("Portolan charts", ["Portolan charts"], False, "map"),
    ("Mappae mundi", ["Mappae mundi"], False, "map"),
    ("Psalter World Map", ["Psalter world map London"], True, "map"),
    # --- frames
    ("Historiated initials", ["Historiated initials"], False, "initials"),
    ("Decorative letters", ["Decorative letters"], False, "initials"),
]
# Maps are hand-picked: Commons holds the same maps many times over, often as
# tiny or halftone scans, and vignettes need resolution.
MAP_PICKS = re.compile(
    r"^(Atlas Catalan BnF btv1b52509636n Sheet \d+|Hereford-Karte|"
    r"14th century Portolan chart of the Mediterranean|BML Le Lointain partie 1 04|"
    r"Portolan 1325 \(Angelino Dalorto\)|Atlantic map from Pietro Vesconte|"
    r"Mapa-m.ndi island.s|World map intermediate between|World map ranulf higden|"
    r"Tavola di Velletri|Giovanni di Paolo Terra Cieli|1250 Arnamagnaeanisches Institut Reykjavik\.|"
    r"Psalter World Map, c\.1265|1375 Roystoch|Silos Apocalypse - BL Add MS 11695)")
MAP_MAX_WIDTH = 7680
ROOT_RANK = {r[0]: i for i, r in enumerate(ROOTS)}   # earlier source owns a shared file
KIND_WIDTH = {"map": 3840}     # Wikimedia standard thumbnail steps
# Broad themed categories reach far into post-medieval art below depth 1.
ROOT_DEPTH = {"Tools in art": 1, "Shields in art": 1, "Medieval weapons in art": 1,
              "Bestiaries": 1, "Mappae mundi": 1, "Portolan charts": 1, "Decorative letters": 1}

# Used ONLY when a file in one of these manuscripts has no date at all in its
# metadata (common for page scans). Dates are the well-established ones.
KNOWN_DATES = {
    "Royal Armouries Ms. I.33": "c. 1300",
    "Catalan Atlas": "1375",
    "Hereford Mappa Mundi": "c. 1300",
    "Holkham Bible Picture Book": "c. 1320-1330",
    "Queen Mary Psalter": "1310-1320",
    "Smithfield Decretals": "c. 1340",
    "Aberdeen Bestiary": "c. 1200",
    "Maciejowski Bible": "c. 1244-1254",
    "Codex Manesse": "c. 1304-1340",
    "Luttrell Psalter": "c. 1325-1340",
    "Bayeux Tapestry": "1070s",
}

# The pack is European art only. Commons' century categories also hold
# Persian, Arabic, Armenian, South Asian and East Asian manuscripts.
NON_EUROPEAN = re.compile(
    r"shah ?nam|shahnameh|maq[aâ]m[aâ]t|har[iî]r[iî]|kit[aâ]b|had[iî]th|bay[aâ]d|qur.?an|koran|"
    r"persian|arabic|\barab\b|islamic|ilkhanid|mamluk|timurid|jalayirid|injuid|ottoman|"
    r"armenian|matenadaran|georgian|ethiopi|syriac|coptic|sanskrit|sanscrit|nepal|\bindian\b|"
    r"palm[- ]leaf|jain|mughal|chinese|japanese|korean|tibetan|mongol|\bbl or\.|\bor\. ?\d|"
    r"varka|golshah|jami\b|rashid|j[aā]mi. al-taw[aā]r[iī]kh|al-sufi|al-qazwini|aja.ib", re.I)

# Subcategory names that are clearly not manuscripts (themes, places, people)
# Later copies of medieval works (tracings, engravings, book plates,
# facsimiles, replicas). The artwork itself must predate 1450, so these are
# excluded whatever their metadata says.
REPRO_WORDS = re.compile(
    r"reproduc|replica|\bcop(y|ies)\b|calque|tracing|engrav|grav(é|e)e?\b|gravure|"
    r"facsimil|lithograph|recueil|heraldischer atlas|str(ö|oe)hl|kampers|montfaucon|"
    r"stothard|chromolitho|nachbildung|nachzeichnung|\bafter the\b|"
    r"1[6-9]th[- ]century|20th[- ]century|21st[- ]century", re.I)

GENERIC_CAT = re.compile(r"\b1[0-5]th[- ]century\b|\b\d{3,4}s\b|illuminated manuscripts|"
                         r"manuscripts? (in|of|from|by)\b|^manuscripts?\b", re.I)

THEME_WORDS = re.compile(
    r"\b(in|of|with|depicting|showing|by|museum|library|replica|photograph|"
    r"details?|marginalia|drolleries|scenes?|people|animals?|text|initials?|"
    r"calendar|binding|cover|exhibition|stamp|film)\b", re.I)


# --------------------------------------------------------------------------
# HTTP with a global rate limit (<= 1 request/sec) and backoff
# --------------------------------------------------------------------------
class Http:
    """Never faster than 1 req/s. Each 429 slows the pace down (up to one
    request every 4s); long runs of successes speed it back up."""

    def __init__(self, min_interval: float = 1.1):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = USER_AGENT
        self.floor = min_interval
        self.min_interval = min_interval
        self.last = 0.0
        self.ok_streak = 0

    def _wait(self):
        dt = time.monotonic() - self.last
        if dt < self.min_interval:
            time.sleep(self.min_interval - dt)
        self.last = time.monotonic()

    def _throttled(self):
        self.ok_streak = 0
        self.min_interval = min(4.0, self.min_interval + 0.75)

    def _ok(self):
        self.ok_streak += 1
        if self.ok_streak >= 40 and self.min_interval > self.floor:
            self.min_interval = max(self.floor, self.min_interval - 0.25)
            self.ok_streak = 0

    def get(self, url, params=None, stream=False, tries=7, timeout=60, data=None, max_delay=300):
        delay = 5.0
        for attempt in range(tries):
            self._wait()
            try:
                if data is not None:
                    r = self.s.post(url, data=data, timeout=timeout)
                else:
                    r = self.s.get(url, params=params, stream=stream, timeout=timeout)
            except requests.RequestException as e:
                err = str(e)
            else:
                if r.status_code == 200:
                    self._ok()
                    return r
                err = f"HTTP {r.status_code}"
                if r.status_code in (400, 403, 404, 410, 414):
                    raise RuntimeError(err)
                if r.status_code == 429:
                    self._throttled()
                ra = r.headers.get("Retry-After")
                if ra and ra.isdigit():
                    delay = max(delay, min(float(ra), max_delay))
            wait = delay + random.uniform(0, 2)
            print(f"   ! {err}; retrying in {wait:.0f}s ({attempt + 1}/{tries})", flush=True)
            time.sleep(wait)
            delay = min(delay * 2, max_delay)
        raise RuntimeError(f"giving up after {tries} tries: {url}")

    def api(self, **params):
        params = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
        for _ in range(5):
            data = self.get(API, data=params).json()
            if "error" in data and data["error"].get("code") == "maxlag":
                time.sleep(10)
                continue
            if "error" in data:
                raise RuntimeError(data["error"])
            return data
        raise RuntimeError("API maxlag persisted")


# --------------------------------------------------------------------------
# Category crawl (cached)
# --------------------------------------------------------------------------
def cache_path(kind: str, key: str) -> Path:
    h = hashlib.sha1(key.encode()).hexdigest()[:16]
    return CACHE / kind / f"{slugify(key, 50)}-{h}.json"


def resolve_category(http: Http, name: str) -> str | None:
    """Return the canonical category title (follows {{Category redirect}})."""
    p = cache_path("resolve", name)
    if p.exists():
        return json.loads(p.read_text())["title"]
    title = f"Category:{name}"
    result = None
    for _ in range(3):
        d = http.api(action="query", titles=title, prop="categoryinfo|revisions",
                     rvprop="content", rvslots="main")
        page = d["query"]["pages"][0]
        if page.get("missing"):
            break
        info = page.get("categoryinfo", {})
        text = ""
        if page.get("revisions"):
            text = page["revisions"][0]["slots"]["main"].get("content", "")
        m = re.search(r"\{\{\s*(?:Category redirect|Seecat|Cat redirect|Categoryredirect)\s*\|\s*([^}|]+)",
                      text, re.I)
        if m and info.get("size", 0) == 0:
            target = m.group(1).strip()
            title = target if target.lower().startswith("category:") else f"Category:{target}"
            continue
        if info.get("size", 0) > 0:
            result = title
        break
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"title": result}))
    return result


def list_members(http: Http, cat: str) -> dict:
    """Subcategories and file titles of a category, one listing (cached)."""
    p = cache_path("members", cat)
    if p.exists():
        return json.loads(p.read_text())
    out, cont = {"subcats": [], "files": []}, {}
    while True:
        d = http.api(action="query", list="categorymembers", cmtitle=cat,
                     cmtype="subcat|file", cmprop="title|type", cmlimit="500", **cont)
        for m in d["query"]["categorymembers"]:
            out["subcats" if m["type"] == "subcat" else "files"].append(m["title"])
        if "continue" not in d:
            break
        cont = d["continue"]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out))
    return out


INFO_CACHE = CACHE / "imageinfo.jsonl"


def fetch_info(http: Http, titles: list[str]) -> dict[str, dict]:
    """imageinfo + extmetadata for titles, 50 per request (cached per title)."""
    cache = {r["title"]: r["ii"] for r in read_jsonl(INFO_CACHE)}
    todo = [t for t in dict.fromkeys(titles) if t not in cache]
    if todo:
        print(f"  fetching metadata for {len(todo)} files ({len(cache)} cached) ...", flush=True)
    for i in range(0, len(todo), 50):
        batch = todo[i:i + 50]
        d = http.api(action="query", titles="|".join(batch), prop="imageinfo",
                     iiprop="url|size|mime|extmetadata", iiurlwidth=str(THUMB_WIDTH),
                     iiextmetadatafilter="DateTimeOriginal|DateTime|Artist|Credit|"
                                         "LicenseShortName|License|LicenseUrl|UsageTerms|"
                                         "ObjectName|ImageDescription|NonFree|Copyrighted|"
                                         "AttributionRequired|Attribution",
                     iiextmetadatalanguage="en")
        q = d.get("query", {})
        norm = {n["to"]: n["from"] for n in q.get("normalized", [])}
        got = set()
        for page in q.get("pages", []):
            ii = (page.get("imageinfo") or [{}])[0]
            title = page["title"]
            for t in {title, norm.get(title, title)}:
                cache[t] = ii
                append_jsonl(INFO_CACHE, {"title": t, "ii": ii})
                got.add(t)
        for t in batch:  # missing/deleted pages: cache as empty so we don't ask again
            if t not in got:
                cache[t] = {}
                append_jsonl(INFO_CACHE, {"title": t, "ii": {}})
        if (i // 50) % 10 == 9:
            print(f"    {min(i + 50, len(todo))}/{len(todo)}", flush=True)
    return cache


def crawl_root(http: Http, display: str, cat: str, depth: int) -> list[dict]:
    """BFS to `depth` levels of subcategories; returns file entries with path."""
    seen_cats = {cat}
    frontier = [(cat, [display])]
    files: list[dict] = []
    n_cats = 0
    for level in range(depth + 1):
        nxt = []
        for c, path in frontier:
            n_cats += 1
            if n_cats % 25 == 0:
                print(f"  [{display}] {n_cats} categories crawled (depth {level}) ...", flush=True)
            mem = list_members(http, c)
            for f in mem["files"]:
                files.append({"title": f, "category_path": path, "category": c})
            if level < depth:
                for sc in mem["subcats"]:
                    if sc not in seen_cats:
                        seen_cats.add(sc)
                        nxt.append((sc, path + [sc.removeprefix("Category:")]))
        frontier = nxt
    print(f"  [{display}] {n_cats} categories, {len(files)} file entries", flush=True)
    files_unique = list({f["title"]: f for f in reversed(files)}.values())[::-1]
    info = fetch_info(http, [f["title"] for f in files_unique])
    return [{**f, "ii": info.get(f["title"], {})} for f in files_unique]


# --------------------------------------------------------------------------
# Filtering + metadata
# --------------------------------------------------------------------------
def license_ok(em: dict) -> tuple[bool, str, str]:
    v = lambda k: strip_html((em.get(k) or {}).get("value", ""))
    lic = v("License").lower()
    short = v("LicenseShortName")
    if v("NonFree").lower() == "true":
        return False, short, "non-free"
    s = short.lower()
    if lic.startswith("pd") or lic == "cc0" or s.startswith("public domain") or s in ("pd", "cc0"):
        return True, short or "Public domain", ""
    if re.fullmatch(r"cc-by-[\d.]+(-\w+)?", lic) and "-sa" not in lic and "-nc" not in lic and "-nd" not in lic:
        return True, short, ""
    if re.fullmatch(r"cc by [\d.]+", s):
        return True, short, ""
    return False, short, f"license '{short or lic or 'unknown'}'"


def guess_manuscript(display: str, specific: bool, path: list[str], em: dict, title: str) -> str:
    if specific:
        return display
    for sub in path[1:]:
        if (not THEME_WORDS.search(sub) and not GENERIC_CAT.search(sub)):
            return re.sub(r"\s*\(.*?\)\s*$", "", sub).strip() or sub
    obj = strip_html((em.get("ObjectName") or {}).get("value", ""))
    obj = re.sub(r"\s*\b(title|label|date) QS:.*$", "", obj).strip()
    stem = re.sub(r"\.\w{3,4}$", "", title.removeprefix("File:"))
    if obj and len(obj) < 80 and obj.lower() != stem.lower():
        return obj
    # fall back to the file name up to the folio number: "Romance alexander oxford 81v hares" -> "Romance alexander oxford"
    m = re.match(r"(.{6,60}?)[\s_,\-]+(?:fol\.?|f\.|folio|\d{1,3}[rv]\b)", stem, re.I)
    if m and not re.search(r"\d{4,}|IMG|DSC", m.group(1)):
        return m.group(1).strip(" -_,").replace("_", " ")
    if display == "Medieval marginalia":
        return "Unidentified manuscript (marginalia)"
    return display.replace("illuminated manuscripts", "manuscript (unidentified)")


def file_id(title: str) -> str:
    return hashlib.sha1(title.encode()).hexdigest()[:10]


def build_record(entry: dict, display: str, specific: bool, kind: str = "manuscript") -> tuple[dict | None, str]:
    title = entry["title"]
    ii = entry["ii"]
    em = ii.get("extmetadata", {})
    mime = ii.get("mime", "")
    if not mime.startswith("image/") or mime in ("image/svg+xml", "image/gif"):
        return None, f"mime {mime or 'missing'}"
    w, h = ii.get("width", 0), ii.get("height", 0)
    if min(w, h) < MIN_SHORT_SIDE:
        return None, f"too small ({w}x{h})"

    if kind == "map" and not MAP_PICKS.match(title.removeprefix("File:")):
        return None, "map not in the hand-picked list"
    ok, lic_short, why = license_ok(em)
    if not ok:
        return None, why

    raw_date = (em.get("DateTimeOriginal") or {}).get("value", "")
    year, date_text = parse_artwork_date(raw_date)
    where = " / ".join([title] + entry["category_path"][1:])
    if REPRO_WORDS.search(where):
        return None, "later reproduction (title/category)"
    if NON_EUROPEAN.search(where):
        return None, "not European (title/category)"
    date_source = "metadata"
    if year is None and not strip_html(raw_date) and display in KNOWN_DATES:
        year, date_text = parse_artwork_date(KNOWN_DATES[display])
        date_source = "manuscript"
    if year is None:
        return None, f"date unclear: '{strip_html(raw_date)[:80]}'"
    if year > MAX_YEAR:
        return None, f"date too late: '{date_text[:80]}' (latest {year})"

    manuscript = guess_manuscript(display, specific, entry["category_path"], em, title)
    author = strip_html((em.get("Artist") or {}).get("value", ""))
    # The Artist field is sometimes an uploader's note in some other language.
    if (not author or len(author) > 120 or "http" in author or re.search(r"[\u0400-\u04FF\u0600-\u06FF\u4E00-\u9FFF]", author)
            or re.search(r"\b(unknown|anonymous|unidentified)\b|^see\b", author, re.I)):
        author = "Unknown artist"
    name = title.removeprefix("File:")
    desc = strip_html((em.get("ImageDescription") or {}).get("value", ""))
    folio = parse_folio(name, desc)
    want = KIND_WIDTH.get(kind, THUMB_WIDTH)
    url = ii.get("thumburl") if ii.get("width", 0) > THUMB_WIDTH and ii.get("thumburl") else ii.get("url")
    if want != THUMB_WIDTH and url == ii.get("thumburl"):
        url = (url.replace(f"/{THUMB_WIDTH}px-", f"/{want}px-") if ii.get("width", 0) > want
               else ii.get("url"))
    if kind == "map" and w > 2 * KIND_WIDTH["map"] and mime == "image/jpeg":
        url = ii.get("url")          # original; downscaled to MAP_MAX_WIDTH after download
    source_url = ii.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/{title.replace(' ', '_')}"
    lic_url = strip_html((em.get("LicenseUrl") or {}).get("value", ""))
    credit = (f"{manuscript}{', ' + folio if folio else ''} ({date_text[:60]}). "
              f"{author}. {lic_short}, via Wikimedia Commons: {source_url}")
    ext = Path(unquote(url.split("?")[0])).suffix.lower() or ".jpg"
    if ext in (".tif", ".tiff"):
        ext = ".tif"
    fid = file_id(title)
    return {
        "id": fid,
        "file": f"raw/{fid}{ext}",
        "title": name,
        "manuscript": manuscript,
        "root": display,
        "kind": kind,
        "category_path": entry["category_path"],
        "date": date_text[:120],
        "year_latest": year,
        "date_source": date_source,
        "author": author,
        "license": lic_short,
        "license_url": lic_url,
        "credit": credit,
        "source_url": source_url,
        "download_url": url,
        "folio": folio,
        "orig_width": w,
        "orig_height": h,
    }, ""


def download(http: Http, rec: dict) -> bool:
    dest = RAW / Path(rec["file"]).name
    if dest.exists() and dest.stat().st_size > 0:
        return True
    from common import check_disk
    check_disk()
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        # upload.wikimedia.org is stricter than the API: pace downloads at
        # >= 3s and wait out long Retry-After periods instead of failing.
        gap = time.monotonic() - getattr(http, "last_download", 0.0)
        if gap < DOWNLOAD_INTERVAL:
            time.sleep(DOWNLOAD_INTERVAL - gap)
        http.last_download = time.monotonic()
        r = http.get(rec["download_url"], stream=True, timeout=120, tries=12, max_delay=900)
        with tmp.open("wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
        if rec.get("kind") == "map" and rec["orig_width"] > MAP_MAX_WIDTH:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = None
            with Image.open(tmp) as im:
                if im.width > MAP_MAX_WIDTH:
                    size = (MAP_MAX_WIDTH, round(im.height * MAP_MAX_WIDTH / im.width))
                    im.draft("RGB", size)
                    small = im.convert("RGB").resize(size, Image.LANCZOS)
                    small.save(tmp, "JPEG", quality=92)
        tmp.rename(dest)
        return True
    except Exception as e:  # noqa: BLE001
        tmp.unlink(missing_ok=True)
        from common import log
        log(FAILED_LOG, f"{rec['title']}: {e}")
        print(f"   ! download failed: {rec['title']}: {e}", flush=True)
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=0, help="total images to have downloaded (0 = no total cap)")
    ap.add_argument("--per-root", type=int, default=0, help="max images per source root (0 = no cap)")
    ap.add_argument("--depth", type=int, default=2)
    ap.add_argument("--list-only", action="store_true", help="crawl + filter, don't download")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--new", type=int, default=0, help="download at most N images not yet in raw/")
    ap.add_argument("--kinds", default="", help="only these source kinds, e.g. map,objects,initials")
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    print(f"User-Agent: {USER_AGENT}")
    http = Http()

    existing = {r["id"]: r for r in read_jsonl(META)}
    eligible_ids: set[str] = set()
    skipped_lines: list[str] = []
    per_root: dict[str, list[dict]] = defaultdict(list)
    seen_titles: set[str] = set()
    failed_roots: list[str] = []
    stats = defaultdict(lambda: defaultdict(int))

    kinds = {k.strip() for k in args.kinds.split(",") if k.strip()}
    processed_roots: set[str] = set()
    for display, candidates, specific, kind in ROOTS:
        if kinds and kind not in kinds:
            continue
        processed_roots.add(display)
        cat = None
        for c in candidates:
            try:
                cat = resolve_category(http, c)
            except Exception as e:  # noqa: BLE001
                print(f"  ! resolve failed for {c}: {e}")
            if cat:
                break
        if not cat:
            print(f"! No usable Commons category for {display} (tried {candidates})")
            failed_roots.append(display)
            continue
        print(f"* {display} -> {cat}")
        try:
            entries = crawl_root(http, display, cat, min(args.depth, ROOT_DEPTH.get(display, args.depth)))
        except Exception as e:  # noqa: BLE001
            print(f"! crawl failed for {display}: {e}")
            failed_roots.append(display)
            continue
        for e in entries:
            if e["title"] in seen_titles:
                continue
            seen_titles.add(e["title"])
            prev = existing.get(file_id(e["title"]))
            if prev and ROOT_RANK.get(prev.get("root"), 99) < ROOT_RANK[display] \
                    and prev.get("root") not in processed_roots:
                continue        # owned by an earlier source not processed in this run
            rec, why = build_record(e, display, specific, kind)
            if rec is None:
                stats[display]["skipped"] += 1
                skipped_lines.append(f"[{display}] {e['title']}: {why}")
                continue
            stats[display]["eligible"] += 1
            per_root[display].append(rec)
            eligible_ids.add(rec["id"])
            if rec["id"] in existing:          # refresh metadata of earlier downloads
                rec["file"] = existing[rec["id"]]["file"]
                existing[rec["id"]] = rec

    # Records downloaded earlier that the (possibly stricter) filters now
    # reject: drop them from meta.jsonl and park the image in raw/_excluded/.
    if not failed_roots:
        dropped = [r for r in existing.values()
                   if r["id"] not in eligible_ids and r.get("root") in processed_roots]
        if True:
            (RAW / "_excluded").mkdir(exist_ok=True)
            for r in dropped:
                p = RAW / Path(r["file"]).name
                if p.exists():
                    p.rename(RAW / "_excluded" / p.name)
                existing.pop(r["id"])
                print(f"  excluded (no longer eligible): {r['title'][:70]}")
            META.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n"
                                    for r in existing.values()), encoding="utf-8")

    SKIPPED_LOG.write_text("\n".join(skipped_lines) + "\n", encoding="utf-8")
    print(f"\nEligible per source (skips logged to {SKIPPED_LOG.relative_to(RAW.parent)}):")
    for d, s in stats.items():
        print(f"  {d:42s} eligible {s['eligible']:5d}  skipped {s['skipped']:5d}")

    # Selection: shuffle deterministically within each root, then round-robin
    # across roots so a --limit run samples every source. Already-downloaded
    # records are always kept first (resumability).
    rng = random.Random(args.seed)
    queues = []
    for d, recs in per_root.items():
        have = [r for r in recs if r["id"] in existing]
        rest = [r for r in recs if r["id"] not in existing]
        rng.shuffle(rest)
        q = have + rest
        if args.per_root:
            q = q[:max(args.per_root, len(have))]
        queues.append(q)
    selected = []
    while any(queues):
        for q in queues:
            if q:
                selected.append(q.pop(0))
    if args.limit:
        already = [r for r in selected if r["id"] in existing]
        new = [r for r in selected if r["id"] not in existing]
        selected = already + new[:max(0, args.limit - len(already))]

    if args.new:
        already = [r for r in selected if r["id"] in existing]
        new = [r for r in selected if r["id"] not in existing]
        selected = already + new[:args.new]
    print(f"\nSelected {len(selected)} images "
          f"({sum(r['id'] in existing for r in selected)} already downloaded)")
    if args.list_only:
        return

    for i, rec in enumerate(selected, 1):
        if rec["id"] in existing and (RAW / Path(rec["file"]).name).exists():
            continue
        print(f"[{i}/{len(selected)}] {rec['root']}: {rec['title'][:80]}", flush=True)
        if download(http, rec):
            append_jsonl(META, rec)
            existing[rec["id"]] = rec

    retry = [r for r in selected if r["id"] not in existing]
    if retry:
        print(f"\nRetrying {len(retry)} failed downloads after a 10 minute pause ...", flush=True)
        time.sleep(600)
        for rec in retry:
            if download(http, rec):
                append_jsonl(META, rec)
                existing[rec["id"]] = rec

    n = sum(1 for r in read_jsonl(META) if (RAW / Path(r["file"]).name).exists())
    print(f"\nDone. {n} images in raw/, metadata in raw/meta.jsonl")
    if failed_roots:
        print("Failed sources:", ", ".join(failed_roots))
    (RAW / "fetch_summary.json").write_text(json.dumps({
        "eligible": {d: s["eligible"] for d, s in stats.items()},
        "skipped": {d: s["skipped"] for d, s in stats.items()},
        "failed_roots": failed_roots,
    }, indent=2))


if __name__ == "__main__":
    sys.exit(main())
