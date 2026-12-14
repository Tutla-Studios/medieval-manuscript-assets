# Manuscript asset pack

Transparent PNG cutouts (animals, people, armour, weapons, items, buildings,
ships) taken from European illuminated manuscripts and artworks made before
1450, plus a local browser for reviewing and picking them.

```
manuscript-assets/
├── animals/  people/  armour-weapons/  items/  buildings-ships/   ← the assets
├── thumbs/                 256px WebP previews (same sub-folders)
├── manifest.json           one entry per asset (used by the browser)
├── CREDITS.md              attribution, grouped by manuscript
├── browser/index.html      the asset browser
├── fetch.py  extract.py  clean.py  common.py
├── raw/                    downloaded source images + meta.jsonl + logs
├── work/                   extract.py output (candidates) and caches
└── _rejected/              assets removed during review
```

## Setup

Requires Python 3.10–3.12 (3.12 tested). The models need ~4 GB of disk and,
with CUDA, ~6 GB of VRAM; without a GPU everything runs on CPU, just slowly.

```sh
python3.12 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
# NVIDIA GPU: install the CUDA build of torch first
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
pip install -r requirements.txt
```

The scripts choose the device themselves: CUDA, then Apple MPS, then CPU.

Wikimedia asks automated clients to identify themselves. You can optionally
add contact info to the User-Agent:

```sh
export WIKIMEDIA_CONTACT="https://your-site.example/contact"
```

## Pipeline

Every stage is resumable: kill it and run it again, and it picks up where it
stopped.

### 1. Fetch: `python fetch.py`

Crawls these Wikimedia Commons categories and their subcategories to depth 2:
Aberdeen Bestiary, Maciejowski Bible, Codex Manesse, Luttrell Psalter, Bayeux
Tapestry, medieval marginalia, and 13th-/14th-century illuminated manuscripts.
If a category name doesn't exist, it tries the alternatives listed in `ROOTS`
at the top of the script. Commons `{{Category redirect}}` pages are followed.

A file is kept only if:

* its license is public domain, CC0 or CC BY (no SA/NC/ND),
* its **artwork date** (`DateTimeOriginal` in the Commons metadata) is before
  1450. The *latest* possible year is used, so "1440–1460" is rejected and
  "c. 1300" or "13th century" is accepted. Dates that can't be parsed are
  skipped and logged. One exception: for the five named manuscripts, a file
  that has *no date at all* gets that manuscript's well-established date
  (`KNOWN_DATES` in fetch.py, recorded as `date_source: "manuscript"` in the
  metadata).
* it isn't a later copy: titles or categories that mention reproductions,
  tracings, engravings, facsimiles or book plates (e.g. Montfaucon's 1729
  Bayeux tracing) are excluded, whatever date their metadata gives,
* its short side is at least 500px.

Images are downloaded at 1920px wide (a Wikimedia standard thumbnail size) into
`raw/`, and metadata goes to `raw/meta.jsonl` (title, manuscript, date, author,
license, credit line, source URL, folio if it can be read from the title).

Options: `--limit N` (total images, spread round-robin over the sources),
`--per-root N` (cap per source), `--list-only` (crawl and filter, no
downloads).

Logs: `raw/skipped.log` (every skipped file and the reason), `raw/failed.log`
(failed downloads), `raw/fetch_summary.json`.

Politeness: at most 1 API request/sec and one image download every 3s. The pace slows down automatically after HTTP
429, `Retry-After` is honoured, and failures back off exponentially. API
listings are cached in `raw/cache/`, so re-runs make almost no requests.

### 2. Detect + segment: `python extract.py`

* **Grounding DINO** (`IDEA-Research/grounding-dino-base`) is prompted with the
  40 labels, in four groups (animals / people / arms & regalia / things &
  buildings). One prompt with 40 phrases detects noticeably worse.
* Class-agnostic NMS removes double hits (the same figure as both "king" and
  "knight").
* Detection runs on the whole page **and** on a 2×2 grid of overlapping tiles,
  so small marginal figures are found too. A tile detection pressed against a
  tile's inner cut edge is dropped as a probably partial object.
* All ten people prompts (knight, king, monk, …) are used for detection, but
  people are saved under one label, **`figure`**: the detector can't reliably
  tell medieval figure types apart.
* **SAM** (`facebook/sam-vit-huge`, fp16 on CUDA) turns each box into a mask.
  SAM-HQ was tried and gives noise masks in transformers 5.x. The mask is
  cleaned up (keep the main parts, fill speckle holes, anti-alias the edge)
  and saved as a tight RGBA crop with 4px padding.
* A crop is rejected if: it is smaller than 150px on the short side (**100px**
  for armour-weapons and items); its detection confidence is < 0.30 or its SAM
  IoU < 0.85; its mask touches 2+ edges of the image; its mask fills < 12% of
  the box; or its mask is fragmented (3+ large disconnected pieces, e.g. a
  horse cut up by its rider).

Output: `work/candidates/{category}/*.png`, `work/candidates.jsonl` and
`work/extract_rejects.jsonl` (every rejected crop and why).
Tune with `--box-thr`, `--mask-thr`, `--det-model`, `--sam-model`
(e.g. `facebook/sam-vit-huge`). `--redo` starts over.

### 3. Clean: `python clean.py`

* Removes near-duplicates using perceptual hashes (pHash + dHash, composited on
  grey so the transparent area doesn't count) and keeps the larger image.
* Copies the survivors to `{category}/{label}-{manuscript-slug}-{n}.png`. Names
  are stable across re-runs (`work/names.json`).
* Writes 256px WebP thumbnails to `thumbs/`, plus `manifest.json` and `CREDITS.md`.

### Overnight run: `./run_full.sh`

Runs fetch (`--per-root 120`, about 700 source images), then extract, then
clean, appending to `work/full_run.log`. Image downloads are the slow part
(Wikimedia rate-limits them), so expect it to take many hours. If it stops,
run it again: it resumes.

```sh
setsid nohup ./run_full.sh >/dev/null 2>&1 &    # keeps running if you log out
tail -f work/full_run.log
```

## Review

1. `./serve.sh` (or `serve.bat`) and turn on **Review** (or press `R`).
2. `J` / `K` move, `X` marks or unmarks the focused asset as a reject and moves
   on, `U` undoes, `Enter` opens the details. Marks are kept in your browser
   (localStorage), so you can review over several sessions. Use "Marked only"
   to check your picks.
3. **Export rejects.txt**, then save it in `manuscript-assets/`.
4. `python clean.py --apply-rejects` moves those files (and their thumbnails
   leave the pack) to `_rejected/`, and removes them from `manifest.json` and
   `CREDITS.md`. Rejections are remembered in `_rejected/rejected.jsonl`, so a
   later `python clean.py` won't bring them back.

`rejects.txt` takes one relative path per line (`animals/horse-…-3.png`);
bare file names and `#` comments also work.

## Browser

```sh
./serve.sh          # or: serve.bat   — or manually:
python -m http.server 8000      # from manuscript-assets/, then open
                                # http://localhost:8000/browser/
```

It's a static page with no build step. It needs the internet only for Google
Fonts and JSZip from cdnjs.

* Filters for category, label, manuscript and century, with live counts. The
  counts for each filter take the other active filters into account.
* Search across label, manuscript and file name (`/` focuses the box).
* Preview background: **Parchment** (default, #e2c98a with noise; assets drawn
  with `mix-blend-mode: multiply`, as on the map), Chequer, or Ink.
* Click an asset for details: large preview, size, manuscript, folio, date,
  license, credit, source link, plus *copy relative path*, *copy credit* and
  *download PNG*.
* Shift-click selects a range and Ctrl/⌘-click toggles single assets. Then use
  **Download selected as zip** (includes a CREDITS.txt).

## Licensing

The source images are public domain, CC0 or CC BY. Public-domain reproductions
of 2D artworks don't require credit, but giving it is good practice. CC BY
sources **require** attribution: use the `credit` field from `manifest.json`
or the "copy credit" button. See `CREDITS.md`.

## Cleanup pass (v2)

After `refine.py`, a second pass renames cutouts with a stronger model and takes out broken
pieces, cut-up animals, scenes, text, cloth and non-medieval sources:

    .venv/bin/python tidy_features.py   # once per set of cutouts (GPU, ~5 min)
    .venv/bin/python frame_edges.py
    .venv/bin/python tidy.py
    .venv/bin/python clean.py

Removed cutouts are in `_removed/<reason>/`. To bring some back, put their file names
(one per line) in `restore.txt` and run `tidy.py` and `clean.py` again.
New sources need `start.sh` first, which runs fetch, extract, refine and clean in the background.
