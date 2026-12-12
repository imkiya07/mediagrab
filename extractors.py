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
    "youtube": "YouTube extraction failed. Check the link and try again.",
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

    return {"page_title": title, "images": images, "videos": []}


def fetch_marketplace(url: str, platform: str, session=None) -> dict:
    """Fetch a marketplace page and extract media. Raises ExtractError."""
    sess = session or requests.Session()
    try:
        resp = sess.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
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
    result["platform"] = platform
    return result


# --------------------------------------------------------------------------
# YouTube extraction (yt-dlp, no download)
# --------------------------------------------------------------------------

def extract_youtube(url: str) -> dict:
    try:
        import yt_dlp
    except ImportError:
        raise ExtractError("yt-dlp is not installed on the server.")
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception:
        raise ExtractError(BLOCK_MESSAGES["youtube"])
    if not info:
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
