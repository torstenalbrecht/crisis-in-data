import hashlib
import subprocess

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import config, ratelimit
from app.analyze import sniff
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _fresh():
    ratelimit.reset()


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def post(data, **params):
    return client.post("/api/analyze", content=data, params=params)


@pytest.fixture(scope="session")
def photo(tmp_path_factory):
    p = tmp_path_factory.mktemp("m") / "photo.jpg"
    Image.new("RGB", (400, 300), "#2F6F8F").save(p)
    subprocess.run(["exiftool", "-q", "-overwrite_original", "-Make=TestCam", "-Model=One", "-Software=Adobe Photoshop 25",
                    "-DateTimeOriginal=2024:05:01 14:03:22", "-OffsetTimeOriginal=+02:00", "-Orientation#=6",
                    "-GPSLatitude=33.5", "-GPSLatitudeRef=S", "-GPSLongitude=70.25", "-GPSLongitudeRef=W", str(p)], check=True)
    return p.read_bytes()


@pytest.fixture(scope="session")
def clip(tmp_path_factory):
    """Three hard cuts, two seconds each."""
    p = tmp_path_factory.mktemp("m") / "clip.mp4"
    ff("-f", "lavfi", "-i", "color=red:s=320x240:d=2:r=25", "-f", "lavfi", "-i", "color=white:s=320x240:d=2:r=25",
       "-f", "lavfi", "-i", "color=blue:s=320x240:d=2:r=25", "-filter_complex", "concat=n=3:v=1", "-pix_fmt", "yuv420p", p)
    return p.read_bytes()


def test_photo(photo):
    r = post(photo).json()
    assert r["kind"] == "image" and r["sha256"] == hashlib.sha256(photo).hexdigest() and r["size"] == len(photo)
    assert (r["gps"]["lat"], r["gps"]["lon"]) == (-33.5, -70.25)
    assert r["capture_time"] == {"date": "2024-05-01", "time": "14:03", "zone": "+02:00"}
    assert r["media"]["display_width"] == 300  # rotated according to EXIF
    assert r["preview"]["data"].startswith("data:image/jpeg;base64,")
    titles = " | ".join(o["title"] for o in r["observations"])
    assert "TestCam One" in titles and "Photoshop" in titles and "Coordinates" in titles
    assert not any("/tmp" in t["value"] or t["tag"] in ("FileName", "Directory", "SourceFile") for t in r["metadata"])


def test_picture_without_metadata(tmp_path):
    p = tmp_path / "x.png"
    Image.new("RGBA", (50, 50), (255, 0, 0, 0)).save(p)
    r = post(p.read_bytes()).json()
    assert r["capture_time"] is None and r["gps"] == {}
    assert any(o["title"] == "No camera data" for o in r["observations"])


@pytest.mark.parametrize("ext", ["webp", "gif", "tiff", "avif", "heic"])
def test_image_formats(tmp_path, ext):
    if ext == "heic":
        pytest.importorskip("pillow_heif")
    p = tmp_path / f"x.{ext}"
    Image.effect_noise((64, 64), 50).convert("RGB").save(p, "HEIF" if ext == "heic" else None)
    r = post(p.read_bytes())
    assert r.status_code == 200 and r.json()["preview"], r.text


def test_even_frames(clip):
    r = post(clip, frames=6).json()
    assert [f["t"] for f in r["frames"]] == [.5, 1.5, 2.5, 3.5, 4.5, 5.5]
    assert r["media"]["duration"] == 6 and r["media"]["audio"] is None


def test_scene_frames(clip):
    r = post(clip, mode="scene").json()
    assert [f["t"] for f in r["frames"]] == [0, 2, 4]


def test_frame_count_is_capped(clip):
    assert len(post(clip, frames=9999).json()["frames"]) == config.MAX_FRAMES


@pytest.mark.parametrize("ext,args", [("webm", ["-c:v", "libvpx"]), ("mkv", []), ("avi", []), ("mov", [])])
def test_video_formats(tmp_path, ext, args):
    p = tmp_path / f"x.{ext}"
    ff("-f", "lavfi", "-i", "testsrc=d=1:s=160x120", *args, p)
    r = post(p.read_bytes(), frames=2)
    assert r.status_code == 200 and len(r.json()["frames"]) == 2, r.text


def test_rejects_other_files():
    for data in (b"%PDF-1.7 hello", b"#EXTM3U\nfile:///etc/passwd", b"ffconcat version 1.0\nfile /etc/passwd", b"<svg/>"):
        assert post(data).status_code == 422
    assert post(b"").status_code == 400


def test_damaged_video_is_a_clean_error():
    r = post(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 500)
    assert r.status_code == 422 and "video" in r.json()["error"]


def test_damaged_image_still_answers():
    r = post(b"\xff\xd8\xff" + b"junk" * 100)
    assert r.status_code == 200 and r.json()["preview"] is None


def test_size_limit(monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 1)
    assert post(b"x" * 1_100_000).status_code == 413
    # without Content-Length the limit applies while reading
    assert client.post("/api/analyze", content=iter([b"x" * 600_000] * 3)).status_code == 413


def test_rate_limit(monkeypatch, photo):
    monkeypatch.setattr(config, "RATE_LIMIT", 2)
    codes = [client.post("/api/analyze", content=photo, headers={"cf-connecting-ip": "203.0.113.1"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert client.post("/api/analyze", content=photo, headers={"cf-connecting-ip": "203.0.113.2"}).status_code == 200


def test_cross_site_upload_is_refused(photo):
    assert client.post("/api/analyze", content=photo, headers={"sec-fetch-site": "cross-site"}).status_code == 403


def test_nothing_is_left_behind(monkeypatch, tmp_path, photo, clip):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    post(photo), post(clip, mode="scene"), post(b"nonsense")
    assert list(tmp_path.iterdir()) == []


def test_page_and_headers():
    r = client.get("/")
    assert r.status_code == 200 and "unsafe" not in r.headers["content-security-policy"]
    assert r.headers["cache-control"] == "no-store" and "set-cookie" not in r.headers
    assert " style=" not in r.text and "onclick=" not in r.text  # the policy would block both


def test_embed_is_the_tool_without_the_frame():
    page, part = client.get("/").text, client.get("/embed")
    assert part.status_code == 200 and part.text.lstrip().startswith("<div class=\"as\"")
    assert "<html" not in part.text and "<header" not in part.text and 'data-max-mb="' in part.text
    assert 'id="pick"' in part.text and 'class="as"' in page and "tool.css" in page


def test_sniff_does_not_trust_names():
    assert sniff(b"\x00\x00\x00\x18ftypheic") == "heic"
    assert sniff(b"RIFF\x00\x00\x00\x00WAVE") is None
