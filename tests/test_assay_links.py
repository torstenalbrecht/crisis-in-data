"""Assay runs as a separate service under /assay/; the website links to it and explains it in the privacy policy."""
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from app import main

ROOT = Path(main.__file__).parent.parent


def test_nav_and_privacy_link_assay():
    c = TestClient(main.app)
    page = c.get("/methodik").text
    assert '<a href="/assay/" >Assay</a>' in page or '<a href="/assay/">Assay</a>' in page
    priv = c.get("/datenschutz").text
    assert 'id="assay"' in priv and "never on disk" in priv


def test_compose_keeps_assay_offline():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    assert compose["networks"]["assay-inside"]["internal"] is True
    assay = compose["services"]["assay"]
    assert assay["networks"] == ["assay-inside"] and "ports" not in assay
    assert assay["environment"]["ASSAY_BASE_PATH"] == "/assay"
    assert compose["services"]["assay-gateway"]["ports"] == ["127.0.0.1:3018:8080"]


def _fake_assay(monkeypatch, handler):
    import httpx
    from app import assay_proxy
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "assay_upstream", "http://assay-gateway:8080")
    monkeypatch.setattr(assay_proxy, "client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_proxy_forwards_and_keeps_assay_headers(monkeypatch):
    import httpx
    seen = {}

    async def handler(req):
        seen.update(url=str(req.url), method=req.method, body=req.content,
                    ip=req.headers.get("cf-connecting-ip"), site=req.headers.get("sec-fetch-site"))
        async def body():          # streamed as from the real gateway
            yield b"ok"
        return httpx.Response(200, content=body(), headers={"content-type": "application/json",
                                                       "content-security-policy": "default-src 'none'"})
    _fake_assay(monkeypatch, handler)
    r = TestClient(main.app).post("/assay/api/analyze?mode=scene", content=b"\x89PNG data",
                                  headers={"cf-connecting-ip": "1.2.3.4", "sec-fetch-site": "same-origin"})
    assert r.status_code == 200 and r.text == "ok"
    assert seen == {"url": "http://assay-gateway:8080/assay/api/analyze?mode=scene", "method": "POST",
                    "body": b"\x89PNG data", "ip": "1.2.3.4", "site": "same-origin"}
    assert r.headers["content-security-policy"] == "default-src 'none'"   # not the website's CSP


def test_proxy_unreachable_and_unset(monkeypatch):
    import httpx
    from app import assay_proxy

    def down(req):
        raise httpx.ConnectError("down")
    _fake_assay(monkeypatch, down)
    monkeypatch.setattr(assay_proxy, "_embed", {})
    c = TestClient(main.app)
    assert c.post("/assay/api/analyze", content=b"x").status_code == 502
    page = c.get("/assay/")
    assert page.status_code == 503 and "not reachable" in page.text and "app.js" not in page.text
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "assay_upstream", "")
    assert c.get("/assay/").status_code == 404


def test_page_wraps_the_tool_in_the_site(monkeypatch):
    import httpx
    from app import assay_proxy
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.path == "/assay/embed":
            return httpx.Response(200, text='<div class="as" data-base="/assay"><section id="file">TOOL</section></div>')
        return httpx.Response(404)
    _fake_assay(monkeypatch, handler)
    monkeypatch.setattr(assay_proxy, "_embed", {})
    c = TestClient(main.app)
    assert c.get("/assay", follow_redirects=False).headers["location"] == "/assay/"
    r = c.get("/assay/")
    assert r.status_code == 200 and "TOOL" in r.text and 'id="content"' in r.text      # inside the website's layout
    assert '<a href="/assay/" aria-current="page">Assay</a>' in r.text
    assert 'src="/assay/static/app.js"' in r.text and 'href="/assay/static/tool.css"' in r.text
    assert "blob:" in r.headers["content-security-policy"] and r.headers["cache-control"] == "no-store"
    c.get("/assay/")
    assert calls.count("/assay/embed") == 1                                             # cached
    assert c.get("/assay/embed").status_code == 404 and c.get("/assay/docs").status_code == 404


def test_compose_lets_app_reach_gateway_only():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
    app_svc = compose["services"]["app"]
    assert app_svc["environment"]["ASSAY_UPSTREAM"] == "http://assay-gateway:8080"
    assert "assay-inside" not in app_svc["networks"] and "assay-outside" in app_svc["networks"]
