"""Custody-Seite: auf Englisch, Bilder vorhanden, Links gesetzt; alte /en-Adressen leiten um."""
from pathlib import Path

from fastapi.testclient import TestClient

from app import main

STATIC = Path(main.__file__).parent / "static" / "custody"


def test_custody_page():
    c = TestClient(main.app)
    en = c.get("/custody")
    assert en.status_code == 200 and "<h1>Custody</h1>" in en.text and "Three ways to use it" in en.text
    assert "gitlab.com/privacy-and-activism/custody" in en.text
    # Hinweis, dass Crisis in Data selbst keine sozialen Medien sammelt
    assert "does not collect social media" in en.text
    assert c.get("/en/custody", follow_redirects=False).headers["location"] == "/custody"


def test_custody_images_exist():
    c = TestClient(main.app)
    html = c.get("/custody").text
    for name in ("neuer-capture", "detail", "captures", "record", "firefox-knopf", "firefox-popup"):
        assert f"/static/custody/{name}.webp" in html
        for f in (f"{name}.webp", f"{name}@2x.webp"):
            assert (STATIC / f).is_file(), f


def test_custody_support():
    c = TestClient(main.app)
    r = c.get("/custody/support")
    assert r.status_code == 200 and "Common problems" in r.text
    assert "mailto:custody@torstenalbrecht.com" in r.text
    assert "/-/issues" in r.text
    assert "post_unavailable_everywhere" in r.text
    # Hauptseite verlinkt den Support
    assert "/custody/support" in c.get("/custody").text


def test_custody_privacy():
    c = TestClient(main.app)
    r = c.get("/custody/privacy")
    assert r.status_code == 200 and "Privacy policy" in r.text
    for host in ("api.fxtwitter.com", "api.vxtwitter.com", "cdn.syndication.twimg.com"):
        assert host in r.text
    # von Support- und Hauptseite verlinkt
    assert "/custody/privacy" in c.get("/custody/support").text
    assert "/custody/privacy" in c.get("/custody").text
