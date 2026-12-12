"""Watermark removal for MediaGrab (v2).

Downloads a video/image and processes it with the ffmpeg binary shipped by
the ``imageio-ffmpeg`` pip package (so it works on hosts like Render where
no system ffmpeg exists).

Two modes:
- ``delogo`` — ffmpeg's delogo filter interpolates over the chosen
  rectangle. Best for corner logos; a watermark burned into the middle of
  the frame cannot be fully removed, only softened.
- ``crop`` — cuts the watermark strip off entirely (a corner preset picks
  which edge band to remove).

Honest limits are enforced, not hidden: input <= 100 MB, video duration
<= ~3 minutes, region must sit inside the frame and cover at most half
of it.
"""
import os
import re
import subprocess
from urllib.parse import urlparse

import requests

MAX_INPUT_BYTES = 100 * 1024 * 1024          # 100 MB
MAX_VIDEO_SECONDS = 180                      # ~3 minutes
PROCESS_TIMEOUT = 600                        # seconds, hard subprocess cap

DL_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

REGION_PRESETS = ("top-left", "top-right", "bottom-left", "bottom-right")
DEFAULT_W_PCT = 22.0
DEFAULT_H_PCT = 12.0


class CleanError(Exception):
    """User-facing cleaning failure (HTTP status attached)."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------
# ffmpeg plumbing
# --------------------------------------------------------------------------

def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise CleanError("ffmpeg is not available on the server.", 500)


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_DIMS_RE = re.compile(r"Video:[^\n]*?(\d{2,5})x(\d{2,5})")


def probe(path: str) -> dict:
    """Return {'duration': float|None, 'width': int|None, 'height': int|None}
    parsed from `ffmpeg -i` output (imageio-ffmpeg ships no ffprobe)."""
    proc = subprocess.run(
        [ffmpeg_exe(), "-hide_banner", "-i", path],
        capture_output=True, text=True, timeout=60,
    )
    info = proc.stderr or ""
    duration = None
    m = _DURATION_RE.search(info)
    if m:
        duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    width = height = None
    m = _DIMS_RE.search(info)
    if m:
        width, height = int(m.group(1)), int(m.group(2))
    return {"duration": duration, "width": width, "height": height}


# --------------------------------------------------------------------------
# Request validation / geometry
# --------------------------------------------------------------------------

def validate_media_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        raise CleanError("Paste a direct video or image link first.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise CleanError("Only http(s) media URLs can be cleaned.")
    return url


_VIDEO_EXTS = (".mp4", ".webm", ".mov", ".m4v", ".mkv")
_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")


def infer_media_type(url: str, declared: str | None) -> str:
    if declared:
        declared = declared.strip().lower()
        if declared not in ("video", "image"):
            raise CleanError("media_type must be 'video' or 'image'.")
        return declared
    path = urlparse(url).path.lower()
    if path.endswith(_VIDEO_EXTS):
        return "video"
    if path.endswith(_IMAGE_EXTS):
        return "image"
    raise CleanError(
        "Could not tell whether that link is a video or an image — "
        "set media_type explicitly."
    )


def _pct(value, name):
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise CleanError(f"{name} must be a number (percent).")
    return v


def resolve_region(region, w_pct=None, h_pct=None) -> dict:
    """Normalise the request's region into {x, y, w, h, preset} in percent.

    ``region`` is either a preset name ("top-right" …) or a custom dict
    {x, y, w, h} in percent. ``w_pct``/``h_pct`` optionally resize a preset
    (defaults 22% x 12%).
    """
    if isinstance(region, dict):
        try:
            box = {k: _pct(region[k], k) for k in ("x", "y", "w", "h")}
        except KeyError:
            raise CleanError("A custom region needs x, y, w and h (percent).")
        box["preset"] = None
    else:
        name = (region or "bottom-right").strip().lower() \
            if isinstance(region, str) else "bottom-right"
        if name not in REGION_PRESETS:
            raise CleanError(
                "Region must be one of: " + ", ".join(REGION_PRESETS)
                + " — or a custom {x, y, w, h} box."
            )
        w = _pct(w_pct, "w_pct") if w_pct is not None else DEFAULT_W_PCT
        h = _pct(h_pct, "h_pct") if h_pct is not None else DEFAULT_H_PCT
        x = 0.0 if "left" in name else 100.0 - w
        y = 0.0 if "top" in name else 100.0 - h
        box = {"x": x, "y": y, "w": w, "h": h, "preset": name}

    if box["w"] <= 0 or box["h"] <= 0:
        raise CleanError("Region width and height must be bigger than zero.")
    if box["x"] < 0 or box["y"] < 0 or box["x"] >= 100 or box["y"] >= 100:
        raise CleanError("Region starts outside the frame.")
    if box["x"] + box["w"] > 100.5 or box["y"] + box["h"] > 100.5:
        raise CleanError("Region is too big — it extends past the edge of the frame.")
    if box["w"] > 80 or box["h"] > 80 or box["w"] * box["h"] > 5000:
        raise CleanError(
            "Region is too large — watermark removal works on at most "
            "about half the frame. Pick a smaller corner box."
        )
    return box


# --------------------------------------------------------------------------
# Download (same rules as /api/download, plus the 100 MB cap)
# --------------------------------------------------------------------------

def fetch_media(url: str, dest_path: str) -> int:
    """Stream ``url`` to ``dest_path``; returns byte count. Cap: 100 MB."""
    try:
        resp = requests.get(
            url, headers=DL_HEADERS, timeout=60,
            stream=True, allow_redirects=True,
        )
    except requests.RequestException:
        raise CleanError("Could not fetch that file from the source site.", 502)
    with resp:
        if resp.status_code >= 400:
            raise CleanError(
                f"Source site refused the download (HTTP {resp.status_code}).", 502)
        declared = resp.headers.get("Content-Length")
        if declared and int(declared) > MAX_INPUT_BYTES:
            raise CleanError("That file is over the 100 MB limit for cleaning.", 413)
        total = 0
        with open(dest_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=256 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_INPUT_BYTES:
                    f.close()
                    os.unlink(dest_path)
                    raise CleanError(
                        "That file is over the 100 MB limit for cleaning.", 413)
                f.write(chunk)
    return total


# --------------------------------------------------------------------------
# ffmpeg processing
# --------------------------------------------------------------------------

def _delogo_pixels(box: dict, width: int, height: int):
    """Percent box -> pixel box clamped so delogo accepts it (the filter
    needs the rectangle strictly inside the frame)."""
    x = int(round(box["x"] / 100 * width))
    y = int(round(box["y"] / 100 * height))
    w = int(round(box["w"] / 100 * width))
    h = int(round(box["h"] / 100 * height))
    x = min(max(x, 1), max(width - 2, 1))
    y = min(max(y, 1), max(height - 2, 1))
    w = max(4, min(w, width - x - 1))
    h = max(4, min(h, height - y - 1))
    return x, y, w, h


def _crop_pixels(box: dict, width: int, height: int):
    """Percent box -> (crop_w, crop_h, crop_x, crop_y): the frame minus the
    horizontal strip on the preset's edge (bottom strip for bottom-*
    presets, top strip for top-*), of h_pct height."""
    preset = box.get("preset")
    if not preset:
        raise CleanError(
            "Crop mode needs a corner preset — for a custom box use Delogo mode.")
    strip = int(round(box["h"] / 100 * height))
    if preset.startswith("top"):
        cw, ch, cx, cy = width, height - strip, 0, strip
    else:  # bottom-*
        cw, ch, cx, cy = width, height - strip, 0, 0
    if cw < 16 or ch < 16:
        raise CleanError("That crop would remove almost the whole frame — shrink the region.")
    # libx264 wants even dimensions.
    return cw - (cw % 2), ch - (ch % 2), cx, cy


def build_filter(box: dict, mode: str, width: int, height: int) -> str:
    if mode == "delogo":
        x, y, w, h = _delogo_pixels(box, width, height)
        return f"delogo=x={x}:y={y}:w={w}:h={h}"
    if mode == "crop":
        cw, ch, cx, cy = _crop_pixels(box, width, height)
        return f"crop={cw}:{ch}:{cx}:{cy}"
    raise CleanError("Mode must be 'delogo' or 'crop'.")


def process_media(in_path: str, out_path: str, media_type: str,
                  box: dict, mode: str) -> str:
    """Run ffmpeg. Returns out_path. Raises CleanError on failure."""
    info = probe(in_path)
    if media_type == "video":
        if info["duration"] is not None and info["duration"] > MAX_VIDEO_SECONDS:
            raise CleanError(
                f"That video is {int(info['duration'])}s — cleaning is capped "
                f"at about {MAX_VIDEO_SECONDS // 60} minutes on this free tool.")
        if not info["width"]:
            raise CleanError("That file could not be read as a video.", 502)
    else:
        if not info["width"]:
            raise CleanError("That file could not be read as an image.", 502)

    vf = build_filter(box, mode, info["width"], info["height"])
    exe = ffmpeg_exe()
    if media_type == "video":
        cmd = [exe, "-hide_banner", "-y", "-i", in_path, "-vf", vf,
               "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-preset", "veryfast", "-crf", "20",
               "-c:a", "aac", "-movflags", "+faststart", out_path]
    else:
        cmd = [exe, "-hide_banner", "-y", "-i", in_path, "-vf", vf,
               "-frames:v", "1"]
        if out_path.lower().endswith((".jpg", ".jpeg")):
            cmd += ["-q:v", "3"]
        cmd.append(out_path)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=PROCESS_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise CleanError("Processing took too long and was stopped.", 504)
    if proc.returncode != 0 or not os.path.exists(out_path) \
            or os.path.getsize(out_path) == 0:
        tail = (proc.stderr or "").strip().splitlines()
        detail = tail[-1] if tail else "unknown ffmpeg error"
        raise CleanError(f"ffmpeg could not process that file ({detail}).", 502)
    return out_path


def output_name(media_type: str, in_url: str) -> str:
    """Output filename: videos always .mp4; images keep jpg/png/webp."""
    if media_type == "video":
        return "mediagrab-clean.mp4"
    path = urlparse(in_url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if path.endswith(ext):
            return "mediagrab-clean" + (".jpg" if ext == ".jpeg" else ext)
    return "mediagrab-clean.png"
