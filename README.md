# MediaGrab

A three-in-one tool for e-commerce work:

1. **Downloader** — paste a product/video link from **AliExpress, Alibaba, Temu, Etsy, Amazon, Walmart or YouTube** and get the page's downloadable images and videos with thumbnails and one-click Download buttons, plus "Download all images". *(v2: marketplace pages now also yield product videos — see below.)*
2. **Generator** — enter a product name, price and benefits, pick platform (Facebook / TikTok / Instagram / YouTube), language (**English / Bengali**) and tone, and get 5 title variants, a post caption, a product description and hashtags. **Regenerate** produces a fresh combination every click. Pure template/spintax engine — no AI API key needed.
3. **Watermark Remover** *(v2)* — remove a corner logo/watermark from a video or image, either straight from an extracted file ("🧽 Watermark সরাও / Remove" button on every result) or by pasting any direct media link in the Watermark Remover tab.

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

51 tests: platform detection (all 7 domains + unknown), generator variation
across seeds in both languages, extractors against saved fixture HTML
(AliExpress + Amazon, including the v2 AliExpress product-video fixture),
the Flask endpoints, and the watermark remover — validation cases plus
**real ffmpeg processing tests** (generated black image/video with a white
corner "watermark" box; the tests assert the cleaned corner actually
changes). No live network in tests.

## Deploy on Render (Python web service)

- **Build command:** `pip install -r requirements.txt`
- **Start command:** `gunicorn app:app --timeout 300` (the longer timeout
  matters: watermark processing can run past gunicorn's 30s default)
- **Environment:** Python 3; no env vars or secrets required.
- Set the instance to a plan that doesn't sleep if you want instant extracts.
- ffmpeg comes from the **`imageio-ffmpeg`** pip package (it bundles a
  static ffmpeg binary) — no system ffmpeg is installed or needed on
  Render. Note the free tier is slow: cleaning is capped (below) so jobs
  stay feasible there.

## How extraction works

- **YouTube:** yt-dlp `extract_info` (no download) — lists mp4 formats with
  quality (up to the best available) + thumbnails.
- **Marketplaces:** the page is fetched server-side with a desktop
  User-Agent; images are collected from `og:image` / `twitter:image`,
  JSON-LD Product data, and embedded CDN URLs (alicdn, media-amazon,
  walmartimages, etsystatic, kwcdn). Thumbnails are upgraded to the largest
  variant when the URL pattern allows (e.g. alicdn size-suffix stripping,
  Amazon `_AC_SL1500_`), deduped, capped at 30.
- **Product videos (v2):** the same page parse also collects videos —
  `og:video` meta tags, `playUrl`-style fields inside the embedded JSON
  state blobs (how AliExpress ships product videos, usually hosted on
  video-intl.aliexpress-media.com, cloud.video.taobao.com or
  *.alicdn.com), and any other direct `.mp4`/`.webm` URL in the source.
  Known ad/tracker hosts (doubleclick, amazon-adsystem, …) are excluded.
- **Downloads** go through the `/api/download` stream proxy because the
  CDNs block direct browser saves (hotlink protection / CORS).

## Watermark Remover (v2)

`POST /api/clean` with JSON `{media_url, media_type (video|image),
region, mode, w_pct, h_pct}`:

- **region** — a corner preset (`top-left`, `top-right`, `bottom-left`,
  `bottom-right`; default box 22% × 12%, resizable via `w_pct`/`h_pct`)
  or a custom `{x, y, w, h}` box, all in percent of the frame.
- **mode `delogo`** — ffmpeg's delogo filter interpolates over the box.
  Best for corner logos. **mode `crop`** — cuts the top/bottom strip off
  entirely (corner presets only).
- The file is downloaded server-side (same rules as `/api/download`),
  processed in a temp dir, returned as an attachment, and the temp files
  are deleted afterwards. Videos come back as compatible MP4
  (libx264/AAC); images keep their format (jpg/png/webp).
- **Caps:** input ≤ 100 MB, video ≤ ~3 minutes, region ≤ ~half the
  frame. Over the cap you get a clear error, not a silent failure.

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
- Watermark removal is interpolation, not magic: it works well for logos
  in a corner over a fairly plain background. A watermark burned into the
  **middle** of the frame, or one painted flush against the very edge of
  the picture (no clean pixels around it to interpolate from), cannot be
  fully removed — that area will come out softened/blurred. Moving,
  semi-transparent centre watermarks on busy backgrounds will still show.
- On Render's free tier, cleaning a near-cap video (~3 min) can take a
  few minutes; the 100 MB / 3-minute caps exist to keep jobs finishable.
