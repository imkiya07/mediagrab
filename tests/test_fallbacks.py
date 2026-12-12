"""Fallback-route tests: Invidious (YouTube), ASIN image (Amazon),
mobile-variant merge (AliExpress). All HTTP is mocked — no network."""
import pytest
import yt_dlp

import extractors
from extractors import (
    BLOCK_MESSAGES,
    ExtractError,
    _amazon_asin,
    _youtube_video_id,
    extract_youtube,
    fetch_marketplace,
)


# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, status_code=200, text="", headers=None, json_data=None,
                 body=None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}
        self._json = json_data
        self._body = body if body is not None else text.encode()

    def json(self):
        if self._json is None:
            raise ValueError("no json")
        return self._json

    def iter_content(self, chunk_size=8192):
        yield self._body

    def close(self):
        pass


class FakeSession:
    """Routes every GET through handler(url, headers); records calls."""

    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def get(self, url, headers=None, **kwargs):
        self.calls.append((url, headers or {}))
        return self.handler(url, headers or {})


class AlwaysFailYDL:
    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        raise Exception("Sign in to confirm you're not a bot")


@pytest.fixture
def fail_ydl(monkeypatch):
    monkeypatch.setattr(yt_dlp, "YoutubeDL", AlwaysFailYDL)


# --------------------------------------------------------------------------
# YouTube video-ID parsing
# --------------------------------------------------------------------------

def test_video_id_forms():
    assert _youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=9") == "dQw4w9WgXcQ"
    assert _youtube_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert _youtube_video_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert _youtube_video_id("https://www.youtube.com/embed/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert _youtube_video_id("https://www.youtube.com/watch?v=short") is None
    assert _youtube_video_id("https://example.com/") is None


# --------------------------------------------------------------------------
# YouTube — Invidious fallback
# --------------------------------------------------------------------------

INVIDIOUS_JSON = {
    "title": "Fallback Test Video",
    "videoThumbnails": [
        {"quality": "maxres", "url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg",
         "width": 1280, "height": 720},
        {"quality": "sddefault", "url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/sddefault.jpg",
         "width": 640, "height": 480},
    ],
    "formatStreams": [
        {"url": "https://inv.example/latest_version?id=dQw4w9WgXcQ&itag=22",
         "mimeType": "video/mp4; codecs=\"avc1.64001F, mp4a.40.2\"",
         "quality": "720p", "resolution": "720p"},
        {"url": "https://inv.example/latest_version?id=dQw4w9WgXcQ&itag=43",
         "mimeType": "video/webm; codecs=\"vp8.0, vorbis\"",
         "quality": "360p", "resolution": "360p"},
    ],
    "adaptiveFormats": [
        {"url": "https://inv.example/latest_version?id=dQw4w9WgXcQ&itag=137",
         "type": "video/mp4; codecs=\"avc1.640028\"",
         "resolution": "1080p", "bitrate": "2500000"},
        {"url": "https://inv.example/latest_version?id=dQw4w9WgXcQ&itag=140",
         "type": "audio/mp4; codecs=\"mp4a.40.2\"",
         "resolution": None, "bitrate": "128000"},
    ],
}


def test_invidious_second_instance_succeeds(fail_ydl, monkeypatch):
    called_hosts = []

    def fake_get(url, **kwargs):
        host = url.split("/")[2]
        called_hosts.append(host)
        if host == extractors.INVIDIOUS_INSTANCES[0]:
            return FakeResponse(503, text="instance down")
        return FakeResponse(200, json_data=dict(INVIDIOUS_JSON))

    monkeypatch.setattr(extractors.requests, "get", fake_get)
    result = extract_youtube("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    # First instance failed, second answered — no third call.
    assert called_hosts == list(extractors.INVIDIOUS_INSTANCES[:2])
    assert result["via"] == "invidious"
    assert result["platform"] == "youtube"
    assert result["page_title"] == "Fallback Test Video"
    assert result["images"][0]["url"].endswith("maxresdefault.jpg")

    vids = result["videos"]
    # formatStreams first (mp4 then webm), then adaptive mp4 video-only;
    # the audio/mp4 adaptive format is excluded.
    assert [v["quality"] for v in vids] == ["720p", "360p", "1080p · video only"]
    assert [v["ext"] for v in vids] == ["mp4", "webm", "mp4"]


def test_invidious_all_fail_keeps_blocked_error(fail_ydl, monkeypatch):
    called_hosts = []

    def fake_get(url, **kwargs):
        called_hosts.append(url.split("/")[2])
        return FakeResponse(404, text="nope")

    monkeypatch.setattr(extractors.requests, "get", fake_get)
    with pytest.raises(ExtractError) as excinfo:
        extract_youtube("https://youtu.be/dQw4w9WgXcQ")

    assert str(excinfo.value) == BLOCK_MESSAGES["youtube"]
    assert called_hosts == list(extractors.INVIDIOUS_INSTANCES)


def test_invidious_instance_without_streams_is_skipped(fail_ydl, monkeypatch):
    def fake_get(url, **kwargs):
        host = url.split("/")[2]
        if host == extractors.INVIDIOUS_INSTANCES[0]:
            return FakeResponse(200, json_data={"title": "x", "formatStreams": [],
                                                "adaptiveFormats": []})
        return FakeResponse(200, json_data=dict(INVIDIOUS_JSON))

    monkeypatch.setattr(extractors.requests, "get", fake_get)
    result = extract_youtube("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert result["via"] == "invidious"
    assert result["videos"]


# --------------------------------------------------------------------------
# Amazon — ASIN main-image fallback
# --------------------------------------------------------------------------

ASIN_URL = "https://images-na.ssl-images-amazon.com/images/P/B0CXYZ1234.01._SCLZZZZZZZ_.jpg"


def test_amazon_asin_parsing():
    assert _amazon_asin("https://www.amazon.com/Some-Product/dp/B0CXYZ1234/ref=sr_1_1") == "B0CXYZ1234"
    assert _amazon_asin("https://www.amazon.co.uk/gp/product/B08N5WRWNW") == "B08N5WRWNW"
    assert _amazon_asin("https://www.amazon.com/product/B07FZ8S74R") == "B07FZ8S74R"
    assert _amazon_asin("https://www.amazon.com/s?k=shoes") is None


def _amazon_session(image_headers):
    def handler(url, headers):
        if "images-na.ssl-images-amazon.com" in url:
            return FakeResponse(200, headers=image_headers)
        return FakeResponse(403, text="<html>robot check</html>")
    return FakeSession(handler)


def test_amazon_asin_fallback_valid_image():
    sess = _amazon_session({"Content-Type": "image/jpeg",
                            "Content-Length": "58231"})
    result = fetch_marketplace(
        "https://www.amazon.com/Some-Product/dp/B0CXYZ1234", "amazon", session=sess)
    assert result["via"] == "asin-image"
    assert result["page_title"] == "Amazon product B0CXYZ1234"
    assert result["images"] == [{"url": ASIN_URL, "kind": "image"}]
    assert result["videos"] == []
    assert "main product image only" in result["note"]


def test_amazon_asin_fallback_placeholder_rejected():
    sess = _amazon_session({"Content-Type": "image/jpeg",
                            "Content-Length": "1044"})
    with pytest.raises(ExtractError) as excinfo:
        fetch_marketplace(
            "https://www.amazon.com/Some-Product/dp/B0CXYZ1234", "amazon",
            session=sess)
    assert str(excinfo.value) == BLOCK_MESSAGES["amazon"]


def test_amazon_no_asin_keeps_blocked_error():
    sess = _amazon_session({"Content-Type": "image/jpeg",
                            "Content-Length": "58231"})
    with pytest.raises(ExtractError) as excinfo:
        fetch_marketplace("https://www.amazon.com/s?k=shoes", "amazon",
                          session=sess)
    assert str(excinfo.value) == BLOCK_MESSAGES["amazon"]
    # The ASIN image CDN was never consulted.
    assert not any("images-na" in u for u, _ in sess.calls)


# --------------------------------------------------------------------------
# AliExpress — mobile-variant merge
# --------------------------------------------------------------------------

ALI_URL = "https://www.aliexpress.com/item/1005001234567890.html"
ALI_MOBILE_URL = "https://m.aliexpress.com/item/1005001234567890.html"

ALI_PRIMARY_HTML = """<html><head>
<meta property="og:title" content="Test Widget Pro">
<meta property="og:image" content="https://ae01.alicdn.com/kf/Smain111.jpg">
</head><body></body></html>"""

ALI_MOBILE_HTML = """<html><head><title>Test Widget Pro</title></head><body>
<script>window.__data__ = {"imgList":[
"https://ae01.alicdn.com/kf/Ssecond222.jpg",
"https://ae01.alicdn.com/kf/Sthird333.jpg"],
"playUrl":"https://video-intl.aliexpress-media.com/12345/67890/video.mp4"}</script>
</body></html>"""


def test_aliexpress_thin_result_merges_mobile_variants():
    def handler(url, headers):
        if url == ALI_MOBILE_URL:
            return FakeResponse(200, text=ALI_MOBILE_HTML)
        return FakeResponse(200, text=ALI_PRIMARY_HTML)

    sess = FakeSession(handler)
    result = fetch_marketplace(ALI_URL, "aliexpress", session=sess)

    urls = [i["url"] for i in result["images"]]
    assert urls == [
        "https://ae01.alicdn.com/kf/Smain111.jpg",
        "https://ae01.alicdn.com/kf/Ssecond222.jpg",
        "https://ae01.alicdn.com/kf/Sthird333.jpg",
    ]
    vids = [v["url"] for v in result["videos"]]
    assert vids == ["https://video-intl.aliexpress-media.com/12345/67890/video.mp4"]
    assert result["page_title"] == "Test Widget Pro"
    assert result["via"] == "direct"

    called = [u for u, _ in sess.calls]
    assert ALI_MOBILE_URL in called
    # Variant (b): the desktop URL re-fetched with a mobile user-agent.
    assert any(u == ALI_URL and "iPhone" in h.get("User-Agent", "")
               for u, h in sess.calls)


def test_aliexpress_rich_result_skips_variants():
    rich_html = """<html><head>
    <meta property="og:title" content="Rich Widget">
    <meta property="og:image" content="https://ae01.alicdn.com/kf/Sa1.jpg">
    </head><body><script>
    var x = ["https://ae01.alicdn.com/kf/Sa2.jpg",
             "https://ae01.alicdn.com/kf/Sa3.jpg",
             "https://ae01.alicdn.com/kf/Sa4.jpg"];
    </script></body></html>"""
    sess = FakeSession(lambda url, headers: FakeResponse(200, text=rich_html))
    result = fetch_marketplace(ALI_URL, "aliexpress", session=sess)
    assert len(result["images"]) == 4
    assert len(sess.calls) == 1  # no variant fetches needed


def test_aliexpress_all_variants_blocked_keeps_error():
    sess = FakeSession(lambda url, headers: FakeResponse(403, text="captcha"))
    with pytest.raises(ExtractError) as excinfo:
        fetch_marketplace(ALI_URL, "aliexpress", session=sess)
    assert str(excinfo.value) == BLOCK_MESSAGES["aliexpress"]
    # Primary + both variants were attempted before giving up.
    assert len(sess.calls) == 3
