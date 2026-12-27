import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import pytest
from fastapi.testclient import TestClient

from app import main
from app import textclean as T


def test_safe_markdown_strips_script_and_js_links():
    out = str(T.safe_markdown('# T\n\n<img src=x onerror="alert(1)"> **fett** [a](javascript:alert(2)) [b](https://ok.example)'))
    assert "onerror" not in out and "<img" not in out and "javascript:" not in out
    assert "<strong>fett</strong>" in out and 'href="https://ok.example"' in out


def test_no_inline_scripts_in_templates():
    """The CSP only allows scripts from our own server: no inline scripts or event handlers in templates."""
    import glob
    for path in glob.glob("app/templates/*.html"):
        src = open(path).read()
        assert "<script>" not in src and "onclick=" not in src, path


@pytest.mark.parametrize("url,ok", [("https://a.example/x", True), ("/intern", True), ("#top", True),
                                    ("javascript:alert(1)", False), ("JaVaScRiPt:x", False), ("//evil.example", False),
                                    ("data:text/html,x", False), (None, False)])
def test_safe_href(url, ok):
    assert (T.safe_href(url) == url) is ok


def test_admin_hidden_for_tor_peer_even_with_clearnet_host(monkeypatch):
    monkeypatch.setattr(main, "_tor_ips", lambda: {"testclient"})
    c = TestClient(main.app)
    r = c.get("/admin/channels", headers={"host": "afd-monitor.de", "CF-Connecting-IP": "1.2.3.4"})
    assert r.status_code == 404


def test_client_ip_ignores_headers_over_tor(monkeypatch):
    from starlette.requests import Request
    req = Request({"type": "http", "headers": [(b"cf-connecting-ip", b"9.9.9.9")], "client": ("172.18.0.8", 1)})
    monkeypatch.setattr(main, "_tor_ips", lambda: {"172.18.0.8"})
    assert main._client_ip(req) == "tor"
    monkeypatch.setattr(main, "_tor_ips", lambda: set())
    assert main._client_ip(req) == "9.9.9.9"


def test_cross_site_admin_post_rejected(monkeypatch):
    monkeypatch.setattr(main, "ADMIN_SECRET", "geheim")
    c = TestClient(main.app)
    r = c.post("/admin/login", data={"secret": "geheim"}, headers={"sec-fetch-site": "cross-site"}, follow_redirects=False)
    assert r.status_code == 403
    r = c.post("/admin/login", data={"secret": "geheim"}, headers={"origin": "https://evil.example"}, follow_redirects=False)
    assert r.status_code == 403
    main._login_fails.clear()
    r = c.post("/admin/login", data={"secret": "geheim"}, headers={"sec-fetch-site": "same-origin"}, follow_redirects=False)
    assert r.status_code == 303


def test_csp_has_no_third_party_sources():
    c = TestClient(main.app)
    csp = c.get("/methodik").headers["content-security-policy"]
    assert "script-src 'self';" in csp and "cdn" not in csp
