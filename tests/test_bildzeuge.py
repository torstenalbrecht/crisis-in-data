"""Bildzeuge: Seite, eigene CSP-Ausnahme, Link in der Navigation und auf Ortsseiten."""
from fastapi.testclient import TestClient

from app import main, places


def client():
    return TestClient(main.app)


def test_page_and_csp_exception():
    r = client().get("/bildzeuge")
    assert r.status_code == 200
    assert 'src="/static/bildzeuge.js' in r.text and "cdn." not in r.text
    csp = r.headers["content-security-policy"]
    assert "script-src 'self';" in csp
    for host in ("maptiles.arcgis.com", "tiles.maps.eox.at", "photon.komoot.io", "overpass-api.de"):
        assert host in csp
    assert "geolocation=(self)" in r.headers["permissions-policy"]


def test_other_pages_keep_strict_csp():
    r = client().get("/methodik")
    assert "arcgis" not in r.headers["content-security-policy"]
    assert "geolocation=()" in r.headers["permissions-policy"]
    assert 'href="/bildzeuge"' in r.text


def test_english_page():
    r = client().get("/bildzeuge")
    assert r.status_code == 200 and "Visual Aids: What happened in this place?" in r.text
    assert "Mechanical checks" in r.text and 'data-lang="en"' in r.text and "Mechanische" not in r.text
    assert client().get("/en/bildzeuge", follow_redirects=False).headers["location"] == "/bildzeuge"
    assert "arcgis" in r.headers["content-security-policy"]


def test_satellite_link_for_country():
    p = places.Place(iso3="HTI", code="HTI")
    link = places.satellite_link(p)
    assert link.startswith("/bildzeuge#@") and ",10,,,swipe,Haiti" in link
