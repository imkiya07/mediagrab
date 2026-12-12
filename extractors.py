"""Platform detection + media extraction for MediaGrab.

Honest-failure contract: extractors never fabricate media. If a site blocks
the fetch, we raise ExtractError with a user-facing, per-platform message.
"""
import json
import re
from urllib.parse import urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

MAX_IMAGES = 30

PLATFORM_DOMAINS = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "aliexpress": ("aliexpress.com", "aliexpress.us", "aliexpress.ru"),
    "alibaba": ("alibaba.com",),
    "temu": ("temu.com",),
    "etsy": ("etsy.com",),
    "amazon": ("amazon.com", "amazon.co.uk", "amazon.de", "amazon.ca",
               "amazon.com.au", "amazon.in", "amzn.to"),
    "walmart": ("walmart.com",),
}

BLOCK_MESSAGES = {
    "amazon": "Amazon blocked the automatic fetch (bot protection). Try again later, or use a YouTube / other link for this product.",
    "aliexpress": "AliExpress blocked the automatic fetch (captcha/bot protection). Try again later, or open the page and copy a direct image link.",
    "alibaba": "Alibaba blocked the automatic fetch (bot protection). Try again later.",
    "temu": "Temu blocked the automatic fetch (bot protection). Try again later, or use a different link for this product.",
    "etsy": "Etsy blocked the automatic fetch (bot protection). Try again later.",
    "walmart": "Walmart blocked the automatic fetch (bot protection). Try again later.",
    "youtube": "YouTube blocked this server's request — this happens with datacenter IPs; the downloader works for the marketplace sites and the generator is unaffected.",
}


class ExtractError(Exception):
    """User-facing extraction failure."""


def detect_platform(url: str) -> str | None:
    """Return the platform key for a URL, or None if unsupported."""
    if not url:
        return None
    try:
        host = (urlparse(url.strip()).hostname or "").lower()
    except ValueError:
        return None
    if host.startswith("www."):
        host = host[4:]
    if host.startswith("m."):
        host = host[2:]
    for platform, domains in PLATFORM_DOMAINS.items():
        for d in domains:
            if host == d or host.endswith("." + d):
                return platform
    return None


# --------------------------------------------------------------------------
# URL helpers
# --------------------------------------------------------------------------

_ALICDN_SIZE_RE = re.compile(r"_\d+x\d+(?:q\d+)?(?:\.(?:jpg|jpeg|png|webp))?(?=\.(?:jpg|jpeg|png|webp)$)", re.I)
_GENERIC_SIZE_RE = re.compile(r"([._-]\d{2,4}x\d{2,4})(?=\.(?:jpg|jpeg|png|webp)$)", re.I)


def upgrade_image_url(url: str) -> str:
    """Best-effort upgrade of a thumbnail URL to its largest variant.

    alicdn (AliExpress/Alibaba) URLs carry a ``_220x220.jpg``-style suffix
    after the real extension; stripping it yields the full-size image.
    Amazon media URLs use ``._AC_SL1500_`` style tokens — handled too.
    Anything unrecognised is returned unchanged.
    """
    if "alicdn.com" in url or "alicdn" in url:
        new = _ALICDN_SIZE_RE.sub("", url)
        # also handle trailing _.webp style: file.jpg_220x220.jpg_.webp
        new = re.sub(r"_\d+x\d+\.(?:jpg|png)_\.webp$", lambda m: "." + m.group(0).split(".")[-2], new) if False else new
        return new
    if "media-amazon.com" in url or "images-amazon.com" in url or "ssl-images-amazon" in url:
        return re.sub(r"\._[^.]+_(?=\.(?:jpg|jpeg|png))", "._AC_SL1500_", url)
    if "walmartimages.com" in url:
        # Walmart serves ?odnHeight=&odnWidth= params; request bigger.
        base = url.split("?")[0]
        return base + "?odnHeight=2000&odnWidth=2000&odnBg=FFFFFF"
    return url


def _clean_url(url: str) -> str:
    url = url.strip().replace("\\/", "/")
    if url.startswith("//"):
        url = "https:" + url
    return url


def _dedupe(items):
    seen = set()
    out = []
    for it in items:
        key = it["url"]
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out


# --------------------------------------------------------------------------
# HTML marketplace extraction
# --------------------------------------------------------------------------

def _jsonld_images(soup: BeautifulSoup):
    urls = []
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(tag.string or "")
        except (ValueError, TypeError):
            continue
        nodes = data if isinstance(data, list) else [data]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            if "@graph" in node and isinstance(node["@graph"], list):
                nodes.extend(n for n in node["@graph"] if isinstance(n, dict))
                continue
            img = node.get("image")
            if isinstance(img, str):
                urls.append(img)
            elif isinstance(img, list):
                urls.extend(u for u in img if isinstance(u, str))
            elif isinstance(img, dict) and img.get("url"):
                urls.append(img["url"])
    return urls


def _meta_image(soup: BeautifulSoup, prop: str):
    tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
    if tag and tag.get("content"):
        return tag["content"]
    return None


# Embedded-state image hosts we trust per platform family.
_EMBEDDED_IMG_RE = re.compile(
    r"https?://[^\s\"'\\<>]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s\"'\\<>]*)?",
    re.I,
)
_TRUSTED_HOSTS = (
    "alicdn.com",            # AliExpress / Alibaba
    "media-amazon.com", "images-amazon.com", "ssl-images-amazon.com",
    "walmartimages.com",
    "etsystatic.com",        # Etsy
    "kwcdn.com", "temu.com",  # Temu CDN
)


def _embedded_images(html: str):
    found = []
    for m in _EMBEDDED_IMG_RE.finditer(html):
        u = _clean_url(m.group(0))
        if any(h in u for h in _TRUSTED_HOSTS):
            found.append(u)
    return found


# --------------------------------------------------------------------------
# Video extraction (marketplace pages)
# --------------------------------------------------------------------------

# Direct video files embedded anywhere in the page source / JSON blobs.
_EMBEDDED_VID_RE = re.compile(
    r"https?://[^\s\"'\\<>]+?\.(?:mp4|webm)(?:\?[^\s\"'\\<>]*)?",
    re.I,
)

# JSON keys AliExpress / Alibaba / Temu use for playable product videos,
# e.g. "playUrl":"https://video-intl.aliexpress-media.com/.../x.mp4"
_JSON_VIDEO_KEY_RE = re.compile(
    r'"(?:playUrl|play_url|videoUrl|video_url|mp4Url|mp4_url|videoPlayUrl|'
    r'videoSrc|mediaUrl)"\s*:\s*"([^"]+)"',
    re.I,
)

# Hosts that serve ads / trackers, never product videos.
_AD_HOSTS = (
    "doubleclick.net", "googlesyndication.com", "google-analytics.com",
    "googletagmanager.com", "amazon-adsystem.com", "ads.yahoo.com",
    "adservice.google.com", "moatads.com", "scorecardresearch.com",
    "facebook.net",
)


def _is_ad_url(url: str) -> bool:
    low = url.lower()
    return any(h in low for h in _AD_HOSTS)


def _video_entry(url: str, quality: str = "Product video") -> dict:
    ext = "webm" if ".webm" in url.lower() else "mp4"
    return {"url": url, "kind": "video", "ext": ext, "quality": quality}


def _embedded_videos(html: str, soup: BeautifulSoup | None = None):
    """Collect direct product-video URLs from a marketplace page.

    Sources: og:video / twitter:player meta tags, ``playUrl``-style fields
    in the embedded JSON state blobs (how AliExpress ships its product
    videos, usually on video-intl.aliexpress-media.com /
    cloud.video.taobao.com / *.alicdn.com), and any other direct
    .mp4/.webm URL in the source. Ad/tracker hosts are excluded.
    """
    found = []
    if soup is not None:
        for prop in ("og:video", "og:video:url", "og:video:secure_url",
                     "twitter:player:stream"):
            v = _meta_image(soup, prop)
            if v:
                found.append(v)
    for m in _JSON_VIDEO_KEY_RE.finditer(html):
        found.append(m.group(1))
    for m in _EMBEDDED_VID_RE.finditer(html):
        found.append(m.group(0))

    videos = []
    for raw in found:
        u = _clean_url(raw)
        if not u.startswith("http"):
            continue
        if not re.search(r"\.(?:mp4|webm)(?:\?|$)", u, re.I):
            continue
        if _is_ad_url(u):
            continue
        videos.append(_video_entry(u))
    return _dedupe(videos)


def _is_junk_image(url: str) -> bool:
    low = url.lower()
    junk = ("sprite", "icon", "logo", "placeholder", "grey.gif", "transparent",
            "pixel", "spacer", "loading", "blank.gif", "1x1")
    return any(j in low for j in junk)


def extract_from_html(html: str, page_url: str = "") -> dict:
    """Parse a marketplace product page's HTML into title + images.

    Pure function — used by the live fetcher and by fixture tests.
    """
    soup = BeautifulSoup(html, "html.parser")

    title = None
    og_title = _meta_image(soup, "og:title")
    if og_title:
        title = og_title.strip()
    if not title and soup.title and soup.title.string:
        title = soup.title.string.strip()

    candidates = []
    for prop in ("og:image", "og:image:secure_url", "twitter:image"):
        v = _meta_image(soup, prop)
        if v:
            candidates.append(v)
    candidates.extend(_jsonld_images(soup))
    candidates.extend(_embedded_images(html))

    images = []
    for raw in candidates:
        u = _clean_url(raw)
        if not u.startswith("http"):
            continue
        if _is_junk_image(u):
            continue
        images.append({"url": upgrade_image_url(u), "kind": "image"})
    images = _dedupe(images)[:MAX_IMAGES]

    videos = _embedded_videos(html, soup)

    return {"page_title": title, "images": images, "videos": videos}


def _fetch_once(url: str, platform: str, sess, headers=None) -> dict:
    """One fetch + parse of a marketplace page. Raises ExtractError."""
    try:
        resp = sess.get(url, headers=headers or HEADERS, timeout=20,
                        allow_redirects=True)
    except requests.RequestException:
        raise ExtractError(BLOCK_MESSAGES.get(platform, "Could not fetch that page. Try again later."))
    if resp.status_code in (403, 429, 503) or resp.status_code >= 400:
        raise ExtractError(BLOCK_MESSAGES.get(platform, "That site blocked the automatic fetch. Try again later."))
    html = resp.text or ""
    low = html.lower()
    if "captcha" in low and len(html) < 20000:
        raise ExtractError(BLOCK_MESSAGES.get(platform, "That site blocked the automatic fetch (captcha). Try again later."))
    result = extract_from_html(html, url)
    if not result["images"] and not result["videos"]:
        raise ExtractError(
            BLOCK_MESSAGES.get(platform, "No downloadable media found on that page.")
            + " (No images could be read from the page.)"
        )
    return result


# --------------------------------------------------------------------------
# Amazon fallback: ASIN main-image (Amazon blocks the full page hard, but
# the per-ASIN image on its media CDN follows a well-known URL pattern)
# --------------------------------------------------------------------------

_ASIN_RE = re.compile(r"/(?:dp|gp/product|product)/([A-Z0-9]{10})(?:[/?]|$)")
_AMAZON_MIN_IMAGE_BYTES = 3000  # smaller than this = "no image" placeholder


def _amazon_asin(url: str):
    m = _ASIN_RE.search(url or "")
    return m.group(1) if m else None


def _amazon_asin_image(asin: str, sess):
    """Return the ASIN's main-image URL if it really exists, else None.

    Amazon answers a tiny placeholder file for ASINs without an image,
    so a valid hit needs HTTP 200, an image content-type, and a body
    bigger than a few KB.
    """
    img_url = (
        f"https://images-na.ssl-images-amazon.com/images/P/{asin}"
        ".01._SCLZZZZZZZ_.jpg"
    )
    try:
        resp = sess.get(img_url, headers=HEADERS, timeout=15, stream=True)
    except requests.RequestException:
        return None
    try:
        if resp.status_code != 200:
            return None
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if not ctype.startswith("image/"):
            return None
        length = resp.headers.get("Content-Length")
        if length is not None:
            try:
                if int(length) < _AMAZON_MIN_IMAGE_BYTES:
                    return None
            except (TypeError, ValueError):
                pass
        else:
            # No length header: read a prefix — placeholders end way
            # before the first full chunk.
            chunk = next(resp.iter_content(chunk_size=4096), b"")
            if len(chunk) < _AMAZON_MIN_IMAGE_BYTES:
                return None
        return img_url
    finally:
        resp.close()


def _amazon_asin_fallback(url: str, sess):
    asin = _amazon_asin(url)
    if not asin:
        return None
    img_url = _amazon_asin_image(asin, sess)
    if not img_url:
        return None
    return {
        "platform": "amazon",
        "page_title": f"Amazon product {asin}",
        "images": [{"url": img_url, "kind": "image"}],
        "videos": [],
        "via": "asin-image",
        "note": "Amazon blocked the full page — showing the main product image only.",
    }


# --------------------------------------------------------------------------
# Amazon fallback 2: Jina Reader. When Amazon walls off the direct fetch,
# the public reader service at r.jina.ai fetches the page from its own
# infrastructure and returns it as markdown text — including the real
# gallery image URLs on m.media-amazon.com. Image IDs can be upgraded to
# the large _AC_SL1500_ variant (verified live 2026-12-12).
# --------------------------------------------------------------------------

_AMAZON_JINA_IMG_RE = re.compile(
    r"https://m\.media-amazon\.com/images/I/[^\s)\"'\\<>]+"
)
_AMAZON_IMG_ID_RE = re.compile(r"/images/I/([A-Za-z0-9+\-]+)")


def _fetch_via_jina(url: str, sess):
    """Fetch a page's text through the Jina Reader proxy; None on failure."""
    try:
        resp = sess.get(
            "https://r.jina.ai/" + url,
            headers={"Accept": "text/plain", "User-Agent": UA},
            timeout=45,
        )
    except requests.RequestException:
        return None
    if resp.status_code != 200:
        return None
    text = resp.text or ""
    return text if text.strip() else None


def _parse_amazon_jina(text: str):
    """Parse Jina Reader markdown of an Amazon page into a result dict.

    Returns None when the text carries no usable product images.
    """
    title = None
    m = re.search(r"^Title:\s*(.+)$", text, re.M)
    if m and m.group(1).strip():
        title = m.group(1).strip()[:200]
    if not title:
        m = re.search(r"^#\s+(.+)$", text, re.M)
        if m and m.group(1).strip():
            title = m.group(1).strip()[:200]

    images = []
    seen_ids = set()
    for raw in _AMAZON_JINA_IMG_RE.findall(text):
        if ".svg" in raw.lower():
            continue
        if _is_junk_image(raw):
            continue
        id_match = _AMAZON_IMG_ID_RE.search(raw)
        if not id_match:
            continue
        image_id = id_match.group(1)
        if image_id in seen_ids:
            continue
        seen_ids.add(image_id)
        images.append({
            "url": f"https://m.media-amazon.com/images/I/{image_id}"
                   "._AC_SL1500_.jpg",
            "kind": "image",
        })
        if len(images) >= MAX_IMAGES:
            break
    if not images:
        return None
    return {
        "platform": "amazon",
        "page_title": title,
        "images": images,
        "videos": [],
        "via": "jina-reader",
        "note": "Amazon blocked the direct fetch — images loaded via a reader service.",
    }


def _amazon_jina_fallback(url: str, sess):
    text = _fetch_via_jina(url, sess)
    if text is None:
        return None
    return _parse_amazon_jina(text)


# --------------------------------------------------------------------------
# AliExpress fallback: the server-fetched desktop page is often a reduced
# version (title + og:image only). The mobile page and a mobile-UA fetch
# frequently carry the full gallery + product video — merge all variants.
# --------------------------------------------------------------------------

_MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
    "Mobile/15E148 Safari/604.1"
)

_ALIEXPRESS_ITEM_RE = re.compile(r"/item/(\d+)(?:\.html)?(?:[/?#]|$)")


def _aliexpress_item_id(url: str):
    m = _ALIEXPRESS_ITEM_RE.search(url or "")
    return m.group(1) if m else None


def _merge_media_results(base, extra):
    if base is None:
        return extra
    if extra is None:
        return base
    return {
        "page_title": base.get("page_title") or extra.get("page_title"),
        "images": _dedupe(base["images"] + extra["images"])[:MAX_IMAGES],
        "videos": _dedupe(base["videos"] + extra["videos"]),
    }


def _aliexpress_merged(url: str, sess, base):
    """Fetch the mobile variants of an AliExpress item and merge media."""
    merged = base
    variants = []
    item_id = _aliexpress_item_id(url)
    if item_id:
        variants.append((f"https://m.aliexpress.com/item/{item_id}.html", None))
    mobile_headers = dict(HEADERS)
    mobile_headers["User-Agent"] = _MOBILE_UA
    variants.append((url, mobile_headers))
    for v_url, v_headers in variants:
        try:
            extra = _fetch_once(v_url, "aliexpress", sess, headers=v_headers)
        except ExtractError:
            continue
        merged = _merge_media_results(merged, extra)
    return merged


def fetch_marketplace(url: str, platform: str, session=None) -> dict:
    """Fetch a marketplace page and extract media. Raises ExtractError.

    Fallbacks (only when the primary path fails or returns thin media):
    AliExpress merges mobile-page variants; Amazon falls back to the
    ASIN main image, then to a reader-service (Jina) copy of the page.
    """
    sess = session or requests.Session()
    result = None
    primary_error = None
    try:
        result = _fetch_once(url, platform, sess)
    except ExtractError as e:
        primary_error = e

    if platform == "aliexpress":
        thin = result is None or (len(result["images"]) < 3 and not result["videos"])
        if thin:
            result = _aliexpress_merged(url, sess, result)
        if result is None:
            raise primary_error
    elif platform == "amazon":
        if result is None:
            fallback = _amazon_asin_fallback(url, sess)
            if fallback is None:
                fallback = _amazon_jina_fallback(url, sess)
            if fallback is not None:
                return fallback
            raise primary_error
        if not result["images"]:
            # The page parsed but carried no images — try the reader
            # copy; keep any videos the primary fetch did find.
            jina = _amazon_jina_fallback(url, sess)
            if jina is not None:
                jina["videos"] = result["videos"]
                return jina
    elif result is None:
        raise primary_error

    result["platform"] = platform
    result.setdefault("via", "direct")
    return result


# --------------------------------------------------------------------------
# YouTube extraction (yt-dlp, no download)
# --------------------------------------------------------------------------

# Fallback chain for YouTube: datacenter IPs (e.g. Render) hit YouTube's
# "sign in to confirm you're not a bot" wall with the default web client.
# Other player clients often get through, so try them in order.
_YOUTUBE_ATTEMPTS = (
    None,  # default clients
    {"extractor_args": {"youtube": {"player_client": ["android"]}}},
    {"extractor_args": {"youtube": {"player_client": ["ios"]}}},
    {"extractor_args": {"youtube": {"player_client": ["web_safari"]}}},
)


def _youtube_attempt_ok(info) -> bool:
    """An attempt succeeds if it returned formats (ideally a usable mp4)."""
    if not info:
        return False
    formats = info.get("formats") or []
    if not formats:
        return False
    for f in formats:
        if f.get("ext") == "mp4" and f.get("vcodec") not in (None, "none") and f.get("url"):
            return True
    return True  # a formats list at all still counts as a successful attempt


def _fetch_youtube_info(url: str):
    """Try each yt-dlp client config in turn; return info dict or None."""
    import yt_dlp

    base = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    for extra in _YOUTUBE_ATTEMPTS:
        opts = dict(base)
        if extra:
            opts.update(extra)
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception:
            continue
        if _youtube_attempt_ok(info):
            return info
    return None


# --------------------------------------------------------------------------
# YouTube fallback: public Invidious instances. yt-dlp is blocked from
# datacenter IPs no matter the player client, but Invidious instances run
# on other IPs and expose a simple JSON API. Instances come and go, so
# try several in order and move on fast.
# --------------------------------------------------------------------------

INVIDIOUS_INSTANCES = (
    "yewtu.be",
    "inv.nadeko.net",
    "invidious.nerdvpn.de",
    "invidious.jing.rocks",
    "invidious.privacyredirect.com",
)

_VIDEO_ID_RE = re.compile(
    r"(?:/shorts/|/embed/|/live/|/v/)([A-Za-z0-9_-]{11})"
)


def _youtube_video_id(url: str):
    """Extract the 11-char video ID from any YouTube URL form, or None."""
    if not url:
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host == "youtu.be" or host.endswith(".youtu.be"):
        vid = parsed.path.strip("/").split("/")[0]
        return vid if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid or "") else None
    from urllib.parse import parse_qs
    v = (parse_qs(parsed.query).get("v") or [None])[0]
    if v and re.fullmatch(r"[A-Za-z0-9_-]{11}", v):
        return v
    m = _VIDEO_ID_RE.search(parsed.path or "")
    return m.group(1) if m else None


def _absolutise(url: str, base: str) -> str:
    if url and url.startswith("/"):
        return base + url
    return url


def _invidious_result(data: dict, base: str):
    """Shape an Invidious /api/v1/videos response into our result dict.

    Returns None when the response carries no playable stream URLs.
    """
    videos = []
    # formatStreams are progressive (audio+video) — list them first.
    for f in data.get("formatStreams") or []:
        u = f.get("url")
        if not u:
            continue
        mime = (f.get("mimeType") or "").lower()
        ext = "mp4" if "mp4" in mime else ("webm" if "webm" in mime else None)
        if not ext:
            continue
        videos.append({
            "url": _absolutise(u, base),
            "quality": f.get("quality") or f.get("resolution") or ext,
            "ext": ext,
        })
    # adaptiveFormats video-only mp4s (higher resolutions, no audio track).
    for f in data.get("adaptiveFormats") or []:
        u = f.get("url")
        if not u:
            continue
        mime = (f.get("type") or f.get("mimeType") or "").lower()
        if not mime.startswith("video/mp4"):
            continue
        res = f.get("resolution") or ""
        videos.append({
            "url": _absolutise(u, base),
            "quality": (res + " · video only") if res else "video only",
            "ext": "mp4",
        })
    if not videos:
        return None

    images = []
    thumbs = sorted(data.get("videoThumbnails") or [],
                    key=lambda t: (t.get("width") or 0), reverse=True)
    for t in thumbs[:4]:
        if t.get("url"):
            images.append({"url": _absolutise(t["url"], base), "kind": "thumbnail"})

    return {
        "platform": "youtube",
        "page_title": data.get("title"),
        "images": _dedupe(images),
        "videos": videos[:12],
        "via": "invidious",
    }


def _fetch_invidious(url: str):
    """Try each Invidious instance's API in order; return result or None."""
    video_id = _youtube_video_id(url)
    if not video_id:
        return None
    for host in INVIDIOUS_INSTANCES:
        base = f"https://{host}"
        try:
            resp = requests.get(
                f"{base}/api/v1/videos/{video_id}",
                headers=HEADERS, timeout=10,
            )
        except requests.RequestException:
            continue
        if resp.status_code != 200:
            continue
        try:
            data = resp.json()
        except ValueError:
            continue
        if not isinstance(data, dict) or data.get("error"):
            continue
        result = _invidious_result(data, base)
        if result is not None:
            return result
    return None


def extract_youtube(url: str) -> dict:
    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        raise ExtractError("yt-dlp is not installed on the server.")
    info = _fetch_youtube_info(url)
    if not info:
        # yt-dlp is walled off from this server's IP — try Invidious.
        fallback = _fetch_invidious(url)
        if fallback is not None:
            return fallback
        raise ExtractError(BLOCK_MESSAGES["youtube"])

    videos = []
    for f in info.get("formats", []) or []:
        if f.get("vcodec") in (None, "none"):
            continue
        if f.get("ext") != "mp4":
            continue
        if not f.get("url"):
            continue
        height = f.get("height")
        videos.append({
            "url": f["url"],
            "quality": f"{height}p" if height else (f.get("format_note") or "mp4"),
            "ext": "mp4",
            "height": height or 0,
        })
    videos.sort(key=lambda v: v["height"], reverse=True)
    for v in videos:
        v.pop("height", None)
    videos = videos[:12]

    images = []
    thumbs = info.get("thumbnails") or []
    thumbs = sorted(thumbs, key=lambda t: (t.get("width") or 0), reverse=True)
    for t in thumbs[:4]:
        if t.get("url"):
            images.append({"url": t["url"], "kind": "thumbnail"})
    if not images and info.get("thumbnail"):
        images.append({"url": info["thumbnail"], "kind": "thumbnail"})

    return {
        "platform": "youtube",
        "page_title": info.get("title"),
        "images": _dedupe(images),
        "videos": videos,
        "via": "direct",
    }


def extract(url: str) -> dict:
    """Top-level: detect platform and extract media from a URL."""
    platform = detect_platform(url)
    if platform is None:
        raise ExtractError(
            "That link is not from a supported site. Supported: AliExpress, Alibaba, "
            "Temu, Etsy, Amazon, Walmart, YouTube."
        )
    if platform == "youtube":
        return extract_youtube(url)
    return fetch_marketplace(url, platform)
