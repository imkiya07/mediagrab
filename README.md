# MediaGrab

A two-in-one tool for e-commerce work:

1. **Downloader** — paste a product/video link from **AliExpress, Alibaba, Temu, Etsy, Amazon, Walmart or YouTube** and get the page's downloadable images (and, for YouTube, video formats) with thumbnails and one-click Download buttons, plus "Download all images".
2. **Generator** — enter a product name, price and benefits, pick platform (Facebook / TikTok / Instagram / YouTube), language (**English / Bengali**) and tone, and get 5 title variants, a post caption, a product description and hashtags. **Regenerate** produces a fresh combination every click. Pure template/spintax engine — no AI API key needed.

## Run locally

```bash
cd mediagrab-app
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py          # http://127.0.0.1:5000
```

Or with gunicorn (production-style):

```bash
.venv/bin/gunicorn app:app --bind 0.0.0.0:5000
```

Health check: `GET /healthz` → `{"ok": true, "yt_dlp": "<version>"}`.

## Tests

```bash
.venv/bin/python -m pytest tests/ -q
```

38 tests: platform detection (all 7 domains + unknown), generator variation
across seeds in both languages, extractors against saved fixture HTML
(AliExpress + Amazon), and the Flask endpoints. No live network in tests.

## Deploy on Render (Python web service)

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `gunicorn app:app`
- **Environment:** Python 3; no env vars or secrets required for v1.
- Set the instance to a plan that doesn't sleep if you want instant extracts.

## How extraction works

- **YouTube:** yt-dlp `extract_info` (no download) — lists mp4 formats with
  quality (up to the best available) + thumbnails.
- **Marketplaces:** the page is fetched server-side with a desktop
  User-Agent; images are collected from `og:image` / `twitter:image`,
  JSON-LD Product data, and embedded CDN URLs (alicdn, media-amazon,
  walmartimages, etsystatic, kwcdn). Thumbnails are upgraded to the largest
  variant when the URL pattern allows (e.g. alicdn size-suffix stripping,
  Amazon `_AC_SL1500_`), deduped, capped at 30.
- **Downloads** go through the `/api/download` stream proxy because the
  CDNs block direct browser saves (hotlink protection / CORS).

## Known limits (honest list)

- Marketplace bot protection is real: Amazon, AliExpress, Temu, Etsy and
  Walmart frequently serve captchas or 403s to datacenter IPs. When that
  happens MediaGrab shows a clear per-platform error — it never invents
  media. Success varies by site and by the host's IP reputation; YouTube
  is the most reliable source.
- YouTube "videos" are the formats YouTube itself offers; the highest
  resolutions are video-only streams (no audio track) — that's how
  YouTube serves them.
- No logins/accounts in v1; private or age-restricted videos can't be read.
