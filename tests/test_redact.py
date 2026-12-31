"""Redact (/redact) works entirely in the browser; the server only delivers the page."""
from fastapi.testclient import TestClient

from app import main


def test_page_nav_and_headers():
    c = TestClient(main.app)
    r = c.get("/redact")
    assert r.status_code == 200
    assert '<a href="/redact" aria-current="page">Redact</a>' in r.text
    assert 'src="/static/vendor/exifr/full.umd.js"' in r.text and "/static/redact.js" in r.text
    assert "<script>" not in r.text and " onclick=" not in r.text        # the CSP allows no inline script
    csp = r.headers["content-security-policy"]
    assert "img-src 'self' data: blob:" in csp and "connect-src 'self'" in csp
    assert r.headers["referrer-policy"] == "no-referrer"


def test_linked_from_home_privacy_and_sitemap(site):
    c, _ = site
    assert 'href="/redact"' in c.get("/").text
    priv = c.get("/datenschutz").text
    assert 'id="redact"' in priv and "not sent to our server" in priv
    assert "/redact</loc>" in c.get("/sitemap.xml").text


def test_static_files_are_served_as_javascript():
    c = TestClient(main.app)
    for path in ("/static/redact.js", "/static/redact-core.mjs"):
        r = c.get(path)
        assert r.status_code == 200 and "javascript" in r.headers["content-type"]
