"""MediaGrab — media downloader + content generator for e-commerce work."""
import random
import re
from urllib.parse import urlparse

import requests
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

import extractors
from generator import generate

app = Flask(__name__)

DL_HEADERS = {
    "User-Agent": extractors.UA,
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}


@app.get("/healthz")
def healthz():
    try:
        import yt_dlp
        version = yt_dlp.version.__version__
    except Exception:
        version = None
    return jsonify({"ok": True, "service": "mediagrab", "yt_dlp": version})


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/extract")
def api_extract():
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "Paste a product or video link first."}), 400
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    try:
        result = extractors.extract(url)
    except extractors.ExtractError as e:
        return jsonify({"error": str(e), "platform": extractors.detect_platform(url)}), 200
    result.setdefault("page_title", None)
    result["error"] = None
    return jsonify(result)


@app.get("/api/download")
def api_download():
    """Stream-proxy a media file so the browser saves it as an attachment.

    Needed because marketplace CDNs use hotlink protection / no CORS,
    so a plain <a download> from the browser fails.
    """
    media_url = (request.args.get("url") or "").strip()
    name = (request.args.get("name") or "mediagrab-file").strip()
    if not media_url:
        return jsonify({"error": "Missing url"}), 400
    parsed = urlparse(media_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return jsonify({"error": "Only http(s) media URLs can be downloaded."}), 400
    name = re.sub(r"[^\w.\-]+", "_", name)[:120] or "mediagrab-file"

    try:
        upstream = requests.get(
            media_url, headers=DL_HEADERS, timeout=30,
            stream=True, allow_redirects=True,
        )
    except requests.RequestException:
        return jsonify({"error": "Could not fetch that file from the source site."}), 502
    if upstream.status_code >= 400:
        upstream.close()
        return jsonify({"error": f"Source site refused the download (HTTP {upstream.status_code})."}), 502

    headers = {
        "Content-Disposition": f'attachment; filename="{name}"',
        "Content-Type": upstream.headers.get("Content-Type", "application/octet-stream"),
    }
    if upstream.headers.get("Content-Length"):
        headers["Content-Length"] = upstream.headers["Content-Length"]

    def gen():
        try:
            for chunk in upstream.iter_content(chunk_size=64 * 1024):
                if chunk:
                    yield chunk
        finally:
            upstream.close()

    return Response(stream_with_context(gen()), headers=headers)


@app.post("/api/generate")
def api_generate():
    data = request.get_json(silent=True) or {}
    result = generate(
        name=data.get("name", ""),
        price=data.get("price", ""),
        benefits=data.get("benefits", ""),
        platform=data.get("platform", "facebook"),
        language=data.get("language", "en"),
        tone=data.get("tone", "friendly"),
        seed=random.randrange(1, 2**31),
    )
    return jsonify(result)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
