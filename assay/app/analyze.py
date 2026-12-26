"""Analysis of one local file with ExifTool, FFmpeg and Pillow.

Uploaded files are hostile until proven otherwise. The type is taken from the first
bytes, never from the name; FFmpeg is told which demuxer to use and may only open
local files, so playlists and similar tricks cannot make it read anything else.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import subprocess
import time
from pathlib import Path

from PIL import Image, ImageOps

from . import config
from .observations import observe

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:  # HEIC then has metadata but no preview
    pass

Image.MAX_IMAGE_PIXELS = 120_000_000
MAX_VIDEO_PIXELS = 40_000_000  # a little above 8K

# type -> (kind, label, FFmpeg demuxer)
TYPES = {
    "jpeg": ("image", "JPEG", None), "png": ("image", "PNG", None),
    "gif": ("image", "GIF", None), "webp": ("image", "WebP", None),
    "tiff": ("image", "TIFF", None), "heic": ("image", "HEIC", None),
    "avif": ("image", "AVIF", None),
    "mov": ("video", "MP4/QuickTime", "mov"),
    "matroska": ("video", "WebM/Matroska", "matroska"),
    "avi": ("video", "AVI", "avi"),
}


class AnalysisError(Exception):
    """Message is shown to the user."""


class Deadline:
    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds

    def left(self) -> float:
        left = self.end - time.monotonic()
        if left <= 0:
            raise AnalysisError("The analysis took too long and was stopped. Try a shorter clip.")
        return left


def sniff(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF":
        return {b"WEBP": "webp", b"AVI ": "avi"}.get(head[8:12])
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "matroska"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand in (b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1"):
            return "heic"
        return "mov"
    if head[4:8] in (b"moov", b"mdat", b"wide", b"free", b"skip"):
        return "mov"
    return None


def _run(cmd: list[str], deadline: Deadline) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=deadline.left())
    except subprocess.TimeoutExpired:
        raise AnalysisError("The analysis took too long and was stopped. Try a shorter clip.") from None


def _image(data: bytes, mime: str = "image/jpeg") -> dict:
    return {"data": f"data:{mime};base64,{base64.b64encode(data).decode()}",
            "sha256": hashlib.sha256(data).hexdigest()}


# ------------------------------------------------------------------ metadata

def read_metadata(path: Path, deadline: Deadline) -> tuple[list[dict], dict]:
    """All embedded tags as (group, tag, value) plus coordinates in decimal degrees."""
    out = _run(["exiftool", "-j", "-a", "-G1", "-c", "%.6f", "--System:all", "--ExifTool:all", str(path)], deadline)
    tags = []
    try:
        raw = json.loads(out.stdout)[0]
    except (ValueError, IndexError):
        raw = {}
    for key, value in raw.items():
        group, _, tag = key.partition(":")
        if not tag or (isinstance(value, str) and value.startswith("(Binary data")):
            continue
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        tags.append({"group": group, "tag": tag, "value": text[:2000]})

    gps: dict = {}
    out = _run(["exiftool", "-j", "-n", "-Composite:GPSLatitude", "-Composite:GPSLongitude",
                "-GPSImgDirection", "-GPSImgDirectionRef", str(path)], deadline)
    try:
        n = json.loads(out.stdout)[0]
        lat, lon = float(n["GPSLatitude"]), float(n["GPSLongitude"])
        # 0/0 is what devices write when they had no fix
        if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0.0, 0.0):
            gps = {"lat": round(lat, 6), "lon": round(lon, 6)}
        if gps and "GPSImgDirection" in n:
            gps["direction"] = round(float(n["GPSImgDirection"]), 1)
            gps["direction_ref"] = {"T": "true", "M": "magnetic"}.get(str(n.get("GPSImgDirectionRef")), "unknown")
    except (ValueError, IndexError, KeyError, TypeError):
        pass
    return tags, gps


def read_thumbnail(path: Path, deadline: Deadline) -> dict | None:
    """Preview stored inside the file. It can survive later cropping or editing."""
    out = _run(["exiftool", "-b", "-ThumbnailImage", str(path)], deadline)
    if not out.stdout.startswith(b"\xff\xd8"):
        return None
    try:
        with Image.open(io.BytesIO(out.stdout)) as im:
            size = im.size
            im.load()
    except Exception:
        return None
    return _image(out.stdout) | {"width": size[0], "height": size[1]}


# -------------------------------------------------------------------- images

def image_preview(path: Path) -> tuple[dict | None, dict]:
    try:
        with Image.open(path) as im:
            info = {"width": im.width, "height": im.height}
            im = ImageOps.exif_transpose(im)
            info["display_width"], info["display_height"] = im.size
            im.thumbnail((1600, 1600))
            if im.mode in ("RGBA", "LA", "P", "PA"):
                im = im.convert("RGBA")
                flat = Image.new("RGB", im.size, "white")
                flat.paste(im, mask=im.getchannel("A"))
                im = flat
            buf = io.BytesIO()
            icc = im.info.get("icc_profile") if im.mode == "RGB" else None
            im.convert("RGB").save(buf, "JPEG", quality=85, icc_profile=icc)
            return _image(buf.getvalue()), info
    except Exception:
        return None, {}


# --------------------------------------------------------------------- video

def _source(path: Path, demuxer: str) -> list[str]:
    return ["-protocol_whitelist", "file", "-f", demuxer, "-i", str(path)]


def probe(path: Path, demuxer: str, deadline: Deadline) -> dict:
    out = _run(["ffprobe", "-v", "error", *_source(path, demuxer),
                "-show_format", "-show_streams", "-of", "json"], deadline)
    try:
        data = json.loads(out.stdout or b"{}")
        video = next(s for s in data["streams"]
                     if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
    except (ValueError, KeyError, StopIteration):
        raise AnalysisError("No readable video track found in this file.") from None
    num, _, den = video.get("avg_frame_rate", "0/1").partition("/")
    fps = float(num) / float(den) if float(den or 0) else 0
    try:
        duration = float(data["format"].get("duration") or video.get("duration") or 0)
    except ValueError:
        duration = 0.0
    if video.get("width", 0) * video.get("height", 0) > MAX_VIDEO_PIXELS:
        raise AnalysisError("The video resolution is too large to process.")
    audio = next((s.get("codec_name") for s in data["streams"] if s["codec_type"] == "audio"), None)
    return {"width": video.get("width"), "height": video.get("height"), "duration": round(duration, 3),
            "fps": round(fps, 3), "codec": video.get("codec_name"), "audio": audio, "_stream": video["index"]}


SCALE = "scale=w='min(1280,iw)':h=-2"
BASE_CMD = ["ffmpeg", "-hide_banner", "-nostdin", "-threads", "2", "-max_pixels", str(MAX_VIDEO_PIXELS)]


def frames_even(path: Path, demuxer: str, info: dict, count: int, deadline: Deadline) -> list[dict]:
    frames = []
    duration = info["duration"]
    times = [duration * (i + .5) / count for i in range(count)] if duration else [0.0]
    for t in times:
        out = _run([*BASE_CMD, "-v", "error", "-ss", f"{t:.3f}", *_source(path, demuxer),
                    "-map", f"0:{info['_stream']}", "-frames:v", "1", "-vf", SCALE,
                    "-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "-"], deadline)
        if out.stdout:
            frames.append({"t": round(t, 2), "source": "interval"} | _image(out.stdout))
    return frames


def frames_scene(path: Path, demuxer: str, info: dict, count: int, workdir: Path, deadline: Deadline) -> list[dict]:
    """The first frame and every hard cut, up to `count`."""
    out = _run([*BASE_CMD, "-v", "info", *_source(path, demuxer), "-map", f"0:{info['_stream']}",
                "-vf", f"select='eq(n,0)+gt(scene,0.3)',showinfo,{SCALE}", "-fps_mode", "passthrough",
                "-frames:v", str(count), "-c:v", "mjpeg", "-q:v", "3", "-f", "image2",
                str(workdir / "f%03d.jpg")], deadline)
    times = re.findall(rb"showinfo.*? pts_time:\s*(-?[\d.]+)", out.stderr)
    frames = []
    for t, file in zip(times, sorted(workdir.glob("f*.jpg"))):
        frames.append({"t": round(float(t), 2), "source": "scene"} | _image(file.read_bytes()))
    return frames


# --------------------------------------------------------------------- entry

def analyze(path: Path, sha256: str, mode: str, count: int, workdir: Path) -> dict:
    deadline = Deadline(config.ANALYSIS_TIMEOUT)
    with path.open("rb") as f:
        ftype = sniff(f.read(32))
    if not ftype:
        raise AnalysisError("This file type is not supported. Use JPEG, PNG, WebP, GIF, TIFF, HEIC, AVIF, "
                            "MP4, MOV, WebM, MKV or AVI.")
    kind, label, demuxer = TYPES[ftype]
    tags, gps = read_metadata(path, deadline)
    result = {"kind": kind, "type": label, "size": path.stat().st_size, "sha256": sha256,
              "metadata": tags, "gps": gps, "frames": [], "preview": None, "thumbnail": None}
    if kind == "image":
        result["preview"], result["media"] = image_preview(path)
        result["thumbnail"] = read_thumbnail(path, deadline)
    else:
        info = probe(path, demuxer, deadline)
        count = max(1, min(count, config.MAX_FRAMES))
        if mode == "scene":
            result["frames"] = frames_scene(path, demuxer, info, count, workdir, deadline)
        else:
            result["frames"] = frames_even(path, demuxer, info, count, deadline)
        info.pop("_stream")
        result["media"] = info
    result["observations"] = observe(result)
    result["capture_time"] = capture_time(result)
    return result


def capture_time(result: dict) -> dict | None:
    """Recorded capture time, split so the shadow calculator can use it."""
    tags = {(t["group"], t["tag"]): t["value"] for t in result["metadata"]}

    def first(*names):
        return next((v for n in names for (g, k), v in tags.items() if k == n), None)

    if result["kind"] == "video":
        # Apple writes local time with offset; the plain QuickTime field is meant to be UTC
        raw, zone = first("CreationDate"), None
        if not raw:
            raw, zone = tags.get(("QuickTime", "CreateDate")), "UTC"
    else:
        raw, zone = first("DateTimeOriginal"), first("OffsetTimeOriginal", "OffsetTime")
    m = re.match(r"(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d)(?::\d\d(?:\.\d+)?)?\s*(Z|[+-]\d\d:\d\d)?", raw or "")
    if not m or m[1] == "0000":
        return None
    zone = m[6] or zone
    return {"date": f"{m[1]}-{m[2]}-{m[3]}", "time": f"{m[4]}:{m[5]}", "zone": "UTC" if zone == "Z" else zone}
