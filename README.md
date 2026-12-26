# Tutla Medieval Asset Library

World's largest medieval asset library: 9,094 transparent PNG cutouts from European manuscripts and art made before 1450:
people, animals, creatures, weapons, objects, buildings, plants, frames, initials and
map markers.

**Website: [medieval.tutla.net](https://medieval.tutla.net)** - search, filter and download one by one, as a selection, or all at once.

**Map maker: [medieval.tutla.net/make](https://medieval.tutla.net/make/)** - paint a medieval map or manuscript page in the browser with the cutouts, forests, rivers, mountains and blackletter text, then download it as a picture.

![All 9,094 cutouts arranged as one picture](artwork/preview-wheel.jpg)

## Download

| | |
|---|---|
| Everything (3.7 GB) | [one zip](https://medieval.tutla.net/download/everything.zip) |
| By category | [release v2.0](https://github.com/Tutla-Studios/medieval-manuscript-assets/releases/tag/v2.0) |
| Single files | [the `png` branch](https://github.com/Tutla-Studios/medieval-manuscript-assets/tree/png) |

The PNGs are on their own branch so that this one stays small. To clone only the code:

```sh
git clone --single-branch https://github.com/Tutla-Studios/medieval-manuscript-assets.git
```

## Licences

Every source picture comes from Wikimedia Commons and is marked there as public domain
(8,836 cutouts), CC0 (242) or CC BY 4.0 (16). The 16 CC BY cutouts need credit.
[CREDITS.md](CREDITS.md) lists every source, and each cutout's page on the website has a
credit line to copy.

The cutouts and their labels were made automatically, so expect some mistakes.

## Run the website

```sh
docker compose up --build      # http://localhost:8080
```

The image holds the pages and thumbnails. On first start it downloads the release zips,
checks their SHA-256 sums and unpacks them into the `/data` volume, which needs about
8 GB. Until that is done, PNG links lead to GitHub.

| Setting | Meaning |
|---|---|
| `SITE_URL` (build argument) | Public address, used in canonical links and the sitemap |
| `ASSET_BASE` (environment) | Where to download the zips from, if not this repo's release |

## What's where

| Folder | Contents |
|---|---|
| `site/` | Page generator (`build.py`, no dependencies), search, the map maker (`static/maker.js`) and styles |
| `data/` | `library.json`, the data behind the site, and the script that makes it |
| `docker/` | nginx configuration and the download script |
| `thumbs/` | 256 px WebP previews |
| `pipeline/` | The scripts that found and cut out the assets, with their own README |
| `artwork/` | Scripts that compose pictures from the cutouts |
