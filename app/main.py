"""Crisis in Data: web application (public data pages, feed, CSV, admin status)."""
import hashlib
import logging
import os
import secrets
import socket
import time
from collections import defaultdict
from typing import Optional

from fastapi import FastAPI, Form, HTTPException, Request
from jinja2 import pass_context as _pass_context
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from app import assay_proxy, i18n, stats
from app.db import SessionLocal

logger = logging.getLogger(__name__)

app = FastAPI(title="Crisis in Data")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
i18n.install(templates)
from app import charts as _charts  # noqa: E402
_charts.install(templates)
# Innermost layer: removes /en before routing. The outer middlewares (admin protection, statistics ...) see
# the real path, so the statistics count German and English pages separately.
app.add_middleware(i18n.LangMiddleware)


def _static_version() -> str:
    """Content of the stylesheet file as a cache buster (?v=...) -- Cloudflare/browsers
    automatically load the new file after every deployment with new CSS."""
    # Content hash instead of modification time: mtime often stays old or the same when unpacking/Docker COPY
    try:
        h = hashlib.sha256()
        for name in ("app/static/site.css", "app/static/site.js"):
            with open(name, "rb") as f:
                h.update(f.read())
        return h.hexdigest()[:10]
    except OSError:
        return "0"


templates.env.globals["static_v"] = _static_version()


def _social() -> dict:
    """Social profiles for the footer (rel="me") and <meta name="fediverse:creator">."""
    from app.config import get_settings
    c = get_settings()
    return {"mastodon": c.mastodon_link, "bluesky": c.bluesky_link, "creator": c.fediverse_creator_ok}


templates.env.globals["social"] = _social


def _leaks() -> dict:
    """GlobaLeaks drop box for header, home page, contact and /hinweis."""
    from app.config import get_settings
    c = get_settings()
    return {"url": c.globaleaks_link, "onion": c.globaleaks_onion_link,
            "on": bool(c.globaleaks_link or c.globaleaks_onion_link)}


templates.env.globals["leaks"] = _leaks


def _http_url(u) -> bool:
    """Only output links from external data if they are http(s) -- no javascript: or similar."""
    return isinstance(u, str) and u.lower().startswith(("https://", "http://"))


templates.env.globals["http_url"] = _http_url


def _source_repo_url() -> str:
    from app.config import get_settings
    u = (get_settings().source_repo_url or "").strip()
    return u if _http_url(u) else ""


templates.env.globals["source_repo_url"] = _source_repo_url


def _crises() -> list:
    """Crises watched by IRC watchlist rank (navigation, home page), the climate crisis last."""
    from app import climate, conflicts
    return [conflicts.get(c) for c in conflicts.by_watchlist(conflicts.enabled_codes())] + ([climate.META] if climate.enabled() else [])


templates.env.globals["crises"] = _crises


def _ai_texts() -> bool:
    from app.config import get_settings
    return bool(get_settings().ai_texts)


templates.env.globals["ai_texts"] = _ai_texts
from app.conflicts import WATCHLIST_EDITION, WATCHLIST_URL  # noqa: E402
templates.env.globals["watchlist_url"] = WATCHLIST_URL
templates.env.globals["watchlist_year"] = WATCHLIST_EDITION


@_pass_context
def _country_name(ctx, iso3: str) -> str:
    from app import places
    return places.country_name(iso3, i18n.lang_of(ctx.get("request")))


templates.env.globals["country_name"] = _country_name

from app.seo import SITE as _SITE  # noqa: E402
templates.env.globals["site_url"] = _SITE   # public address (SITE_URL) for canonical/og in the layout

ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "")
# Without ADMIN_SECRET and without Cloudflare Access, /admin stays LOCKED. Only for local
# development (and the tests) can this be switched off deliberately with ADMIN_ALLOW_OPEN=1.
ADMIN_ALLOW_OPEN = os.environ.get("ADMIN_ALLOW_OPEN", "").lower() in ("1", "true", "yes")

LOGIN_WINDOW = 15 * 60
LOGIN_MAX_FAILS = 10
_login_fails: dict = defaultdict(list)


# ── Origin of a request ──────────────────────────────────────────────────
# The Tor container forwards visitors directly to app:8000. There they can set ANY header
# (Host, CF-Connecting-IP, X-Forwarded-For). Whether a request came via Tor is therefore decided by the
# sender IP of the TCP connection (= IP of the Tor container), never by a header.
TOR_SERVICE_HOST = os.environ.get("TOR_SERVICE_HOST", "tor")
_tor_ip_cache = {"ip": None, "at": 0.0}


def _tor_ips() -> set:
    now = time.time()
    if now - _tor_ip_cache["at"] > 300:
        try:
            _tor_ip_cache["ip"] = {ai[4][0] for ai in socket.getaddrinfo(TOR_SERVICE_HOST, None)}
        except OSError:
            _tor_ip_cache["ip"] = set()
        _tor_ip_cache["at"] = now
    return _tor_ip_cache["ip"] or set()


def _via_tor(request: Request) -> bool:
    peer = request.client.host if request.client else ""
    if peer and peer in _tor_ips():
        return True
    host = request.headers.get("host", "").split(":")[0].lower()
    return host.endswith(".onion")


def _client_ip(request: Request) -> str:
    """IP for rate limits. There is no real IP via Tor -- all Tor visitors share one bucket."""
    if _via_tor(request):
        return "tor"
    return request.headers.get("CF-Connecting-IP") or (request.client.host if request.client else "?")


def _prune(store: dict, window: float, limit: int = 50000) -> None:
    """Keep the rate limit storage small (otherwise it grows with every forged IP)."""
    if len(store) <= limit:
        return
    cutoff = time.time() - window
    for k in [k for k, v in store.items() if not v or v[-1] < cutoff]:
        store.pop(k, None)
    if len(store) > limit:
        store.clear()


def _session_token(secret: str = None) -> str:
    """Value of the admin cookie: derived from the password, but never the password itself."""
    import hmac
    secret = ADMIN_SECRET if secret is None else secret
    return hmac.new(secret.encode(), b"crisisindata-admin-session-v1", hashlib.sha256).hexdigest()


def _login_blocked(ip: str) -> bool:
    now = time.time()
    _prune(_login_fails, LOGIN_WINDOW)
    _login_fails[ip] = [t for t in _login_fails[ip] if t > now - LOGIN_WINDOW]
    return len(_login_fails[ip]) >= LOGIN_MAX_FAILS


def _same_origin(request: Request) -> bool:
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site:
        return fetch_site in ("same-origin", "none")
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return True          # old clients / curl: no browser CSRF possible
    from urllib.parse import urlparse
    host = request.headers.get("host", "").split(":")[0].lower()
    return (urlparse(origin).hostname or "").lower() == host


class AdminProtectionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith("/admin"):
            return await call_next(request)
        # The Tor service bypasses Cloudflare (and therefore Access): don't serve the admin area there.
        if _via_tor(request) and os.environ.get("ALLOW_ADMIN_ONION") != "1":
            return HTMLResponse("Not found", status_code=404)
        # CSRF: writing admin requests only from our own site (browsers set these headers themselves)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not _same_origin(request):
            return HTMLResponse("Anfrage von fremder Seite abgelehnt.", status_code=403)
        # Only a *validly signed* Cloudflare Access token counts (see app/cf_access.py)
        token = request.headers.get("Cf-Access-Jwt-Assertion")
        if token:
            from starlette.concurrency import run_in_threadpool
            from app import cf_access
            if await run_in_threadpool(cf_access.verify, token):
                return await call_next(request)
        if ADMIN_SECRET:
            session_token = request.cookies.get("admin_session")
            if session_token and secrets.compare_digest(session_token, _session_token()):
                return await call_next(request)
            if request.method == "POST" and request.url.path == "/admin/login":
                return await call_next(request)
            return HTMLResponse(content=_login_page(), status_code=401)
        if ADMIN_ALLOW_OPEN:
            return await call_next(request)
        return HTMLResponse("Admin-Bereich gesperrt: ADMIN_SECRET oder Cloudflare Access konfigurieren.",
                            status_code=503)


app.add_middleware(AdminProtectionMiddleware)

# ─── Rate-Limiter ──────────────────────────────────────────────────────────
_rate_store: dict = defaultdict(list)
RATE_LIMIT_WINDOW = 60   # seconds
RATE_LIMIT_MAX    = 60   # requests per window per IP


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Only limit API endpoints
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        ip = _client_ip(request)
        now = time.time()
        _prune(_rate_store, RATE_LIMIT_WINDOW)
        window_start = now - RATE_LIMIT_WINDOW
        _rate_store[ip] = [t for t in _rate_store[ip] if t > window_start]
        if len(_rate_store[ip]) >= (RATE_LIMIT_MAX * 10 if ip == "tor" else RATE_LIMIT_MAX):
            from fastapi.responses import JSONResponse
            return JSONResponse(
                {"error": "Zu viele Anfragen. Bitte warten."},
                status_code=429,
                headers={"Retry-After": str(RATE_LIMIT_WINDOW)},
            )
        _rate_store[ip].append(now)
        return await call_next(request)


app.add_middleware(RateLimitMiddleware)


# External services the browser queries directly on /bildzeuge (images, archive metadata, place search, OSM query)
BILDZEUGE_PATHS = {"/bildzeuge"}
_AZ_TILES = "https://*.maptiles.arcgis.com https://tiles.maps.eox.at"
BILDZEUGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    f"img-src 'self' data: blob: {_AZ_TILES}; media-src blob:; "
    f"connect-src 'self' {_AZ_TILES} https://s3-us-west-2.amazonaws.com https://photon.komoot.io "
    "https://nominatim.openstreetmap.org https://overpass-api.de; "
    "font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


REDACT_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)
ASSAY_PAGE_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src blob:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
    "form-action 'self'"
)


# ─── Security-HTTP-Headers ─────────────────────────────────────────────────
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        if assay_proxy.is_proxied(request.url.path):
            return response      # responses from Assay carry its own, stricter headers
        response.headers["X-Content-Type-Options"]  = "nosniff"
        response.headers["X-Frame-Options"]          = "DENY"
        response.headers["X-XSS-Protection"]         = "1; mode=block"
        response.headers["Referrer-Policy"]           = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"]        = "geolocation=(), microphone=(), camera=()"
        # Only reachable via Cloudflare, so no HSTS needed (CF does that)
        # Everything comes from our own server: no third-party scripts, no CDNs
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        # Exception Bildzeuge: scripts stay our own, but the browser fetches satellite images and place search
        # directly from Esri, EOX and the OpenStreetMap services (see privacy policy) and may ask for the location.
        if request.url.path.rstrip("/") in BILDZEUGE_PATHS:
            response.headers["Content-Security-Policy"] = BILDZEUGE_CSP
            response.headers["Permissions-Policy"] = "geolocation=(self), microphone=(), camera=()"
        # Exception Assay: thumbnails and still frames come as data:/blob:, videos as blob:.
        # No referrer to the image search engines; the page contains what someone is checking right now: don't store it.
        # Redact draws the picture from blob: URLs and offers the clean copy as a blob: download.
        if request.url.path.rstrip("/") == "/redact":
            response.headers["Content-Security-Policy"] = REDACT_CSP
            response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path == "/assay/":
            response.headers["Content-Security-Policy"] = ASSAY_PAGE_CSP
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Cache-Control"] = "no-store"
        # Remove the server header
        if "server" in response.headers: del response.headers["server"]
        return response


app.add_middleware(SecurityHeadersMiddleware)


# ─── Own audience measurement (no cookie, no IP storage; see app/stats.py) ──────────
class StatsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        try:
            path = request.url.path
            if (request.method != "GET" or response.status_code != 200
                    or path.startswith(stats.EXCLUDED_PREFIXES)
                    or not response.headers.get("content-type", "").startswith("text/html")
                    or request.headers.get("dnt") == "1" or request.headers.get("sec-gpc") == "1"):
                return response
            host = request.headers.get("host", "").split(":")[0].lower()
            ua = request.headers.get("user-agent", "")
            channel = "bot" if stats.is_bot(ua) else "onion" if host.endswith(".onion") else "web"
            stats.collector.record(
                path, channel, ip=_client_ip(request), ua=ua,
                referer=request.headers.get("referer", ""),
                own_hosts={host[4:] if host.startswith("www.") else host, _site_host()})
            if stats.collector.due():
                import asyncio
                asyncio.get_running_loop().run_in_executor(None, _flush_stats)
        except Exception:   # measuring must never break a page
            pass
        return response


def _site_host() -> str:
    from urllib.parse import urlparse
    from app.seo import SITE
    return (urlparse(SITE).hostname or "").removeprefix("www.")


def _flush_stats():
    db = SessionLocal()
    try:
        stats.collector.flush(db)
    finally:
        db.close()


app.add_middleware(StatsMiddleware)


def _login_page(error: bool = False) -> str:
    err = '<p class="err">Falsches Passwort.</p>' if error else ''
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Crisis in Data Admin</title>
<style>
  body{{font-family:-apple-system,sans-serif;display:flex;align-items:center;
       justify-content:center;min-height:100vh;margin:0;background:#f5f5f5;}}
  .box{{background:#fff;padding:2rem;border-radius:10px;box-shadow:0 2px 12px rgba(0,0,0,.1);
        max-width:340px;width:100%;}}
  h1{{font-size:1.1rem;margin:0 0 1.25rem;}}
  input{{width:100%;padding:.5rem .65rem;border:1px solid #ddd;border-radius:6px;
         font-size:.95rem;box-sizing:border-box;margin-bottom:.75rem;}}
  button{{width:100%;padding:.5rem;background:#1d4ed8;color:#fff;border:none;
          border-radius:6px;font-size:.95rem;cursor:pointer;}}
  .err{{color:#b91c1c;font-size:.85rem;margin-bottom:.75rem;}}
</style></head><body>
<div class="box">
  <h1>&#128274; Admin-Bereich</h1>
  {err}
  <form method="post" action="/admin/login">
    <input type="password" name="secret" placeholder="Admin-Passwort" autofocus>
    <button type="submit">Anmelden</button>
  </form>
</div></body></html>"""


@app.post("/admin/login")
async def admin_login(request: Request, secret: str = Form(...)):
    ip = _client_ip(request)
    if _login_blocked(ip):
        return HTMLResponse("Zu viele Fehlversuche. Bitte spaeter erneut.", status_code=429,
                            headers={"Retry-After": str(LOGIN_WINDOW)})
    if ADMIN_SECRET and secrets.compare_digest(secret.encode(), ADMIN_SECRET.encode()):
        _login_fails.pop(ip, None)
        response = RedirectResponse("/admin/health", status_code=303)
        response.set_cookie(
            "admin_session", _session_token(),
            httponly=True, samesite="lax", secure=True, max_age=86400 * 30,
        )
        response.delete_cookie("csrf_token")          # used to be readable and derived from the password
        return response
    _login_fails[ip].append(time.time())
    return HTMLResponse(content=_login_page(error=True), status_code=401)


def get_db() -> Session:
    return SessionLocal()


@app.on_event("startup")
def on_startup():
    if not ADMIN_SECRET:
        import logging as _lg
        from app import cf_access as _cf
        if ADMIN_ALLOW_OPEN:
            _lg.getLogger(__name__).warning("ADMIN_ALLOW_OPEN=1: admin area without login -- only use this locally!")
        elif not _cf.enabled():
            _lg.getLogger(__name__).warning("Neither ADMIN_SECRET nor Cloudflare Access is set: /admin is locked.")


@app.on_event("shutdown")
def on_shutdown():
    try:
        _flush_stats()
    except Exception:
        pass


from app import textclean as _tc  # noqa: E402
templates.env.filters["safe_href"] = _tc.safe_href
templates.env.filters["markdown"] = _tc.safe_markdown


# ═══════════════════════════════════════════════════════════════════════════════
# PUBLIC PAGES (German and English, see app/i18n.py)
# ═══════════════════════════════════════════════════════════════════════════════

def _is_climate(slug: str) -> bool:
    from app import climate
    return slug.lower() == climate.SLUG and climate.enabled()


def _conflict_or_404(slug: str):
    from app import conflicts
    c = conflicts.get(slug)
    if not c or c.code not in conflicts.enabled_codes():
        raise HTTPException(404)
    return c


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    from app import climate, data
    db = get_db()
    try:
        cards = data.overview(db, i18n.lang_of(request))
        if climate.enabled():
            cards.append(climate.card(db, i18n.lang_of(request)))
    finally:
        db.close()
    for card in cards:
        card["lead"] = _lead_tile(card.get("tiles") or [])
        card["spark"] = _spark(card)
    return templates.TemplateResponse(request, "home.html", {"cards": cards})


# Home page: one main figure per crisis. Gaza: people killed in total (more telling than one month), otherwise the first tile.
_LEAD_FIRST = ("tile.killed_total",)


def _lead_tile(tiles: list):
    return next((x for x in tiles if x.get("key") in _LEAD_FIRST), None) or (tiles[0] if tiles else None)


def _spark(card: dict, n: int = 12) -> list:
    """Mini columns of the last n values (fatalities per month or temperature per year), height in percent."""
    rows = card.get("temperature") if card.get("climate") else card.get("violence")
    key = "value" if card.get("climate") else "fatalities"
    vals = [max(0.0, float(r.get(key) or 0)) for r in (rows or [])][-n:]
    top = max(vals, default=0)
    if top <= 0:
        return []
    return [{"h": max(2, round(v / top * 100)), "last": i == len(vals) - 1} for i, v in enumerate(vals)]


@app.get("/lage/{slug}", response_class=HTMLResponse)
def crisis_page(request: Request, slug: str):
    from app import data
    from app.models import ConflictEvent
    if _is_climate(slug):
        return climate_page(request)
    c = _conflict_or_404(slug)
    db = get_db()
    try:
        d = data.crisis(db, c.code, i18n.lang_of(request))
        # Map: single events if ACLED access provided them, otherwise district values from HDX HAPI
        from app.lage_data import district_map
        d["map_events"] = bool(db.scalar(select(func.count(ConflictEvent.id)).where(ConflictEvent.conflict == c.code)))
        dm = {} if d["map_events"] else district_map(db, c.code)
        d["map_since"], d["map_until"] = dm.get("since"), dm.get("until")
        d["has_points"] = d["map_events"] or bool(dm.get("points"))
        d["fetched"] = max((f["collected"] for f in d["freshness"].values() if f["collected"]), default=None)
    finally:
        db.close()
    return templates.TemplateResponse(request, "crisis.html", d)


# ─── Places: search, place pages (app/places.py), fact sheets and reports (app/pipeline/place_*.py) ────────

@app.get("/suche", response_class=HTMLResponse)
def search_page(request: Request, q: str = ""):
    from app import places
    lang = i18n.lang_of(request)
    q = (q or "")[:80]
    db = get_db()
    try:
        hits = places.search(db, q, lang, limit=40) if q.strip() else []
        countries = places.countries(db, lang)
    finally:
        db.close()
    return templates.TemplateResponse(request, "search.html", {"q": q, "hits": hits, "countries": countries})


@app.get("/api/orte")
def places_api(request: Request, q: str = "", lang: str = ""):
    """Suggestions for the search field (small, for our own site). For programs: /api/v1/orte."""
    from app import places
    lang = lang if lang in i18n.LANGS else i18n.lang_of(request)
    db = get_db()
    try:
        hits = places.search(db, (q or "")[:80], lang, limit=10)
    finally:
        db.close()
    return JSONResponse([{"name": p.name(lang), "context": ", ".join(x for x in (p.admin1 if p.level == 2 else "",
                          places.country_name(p.iso3, lang) if p.level else "") if x),
                          "level": p.level, "url": i18n.prefixed(p.path, lang)} for p in hits])


def _place_or_404(db, rest: str):
    from app import places
    parts = [x for x in (rest or "").split("/") if x]
    if not 1 <= len(parts) <= 3:
        raise HTTPException(status_code=404)
    p = places.resolve(db, *parts)
    if p is None:
        raise HTTPException(status_code=404)
    return p


# ── Open interface (read-only). Docs: /presse ──
API_HEADERS = {"Access-Control-Allow-Origin": "*", "Cache-Control": "public, max-age=900"}


def _api_sheet(row, include_acled: bool) -> dict:
    from app import places
    import json as _json
    sheet = _json.loads(row.facts)
    return sheet if include_acled else places.without_acled(sheet)


def _version_meta(row) -> dict:
    return {"id": row.id, "valid_from": row.valid_from.isoformat() if row.valid_from else None,
            "checked_at": row.checked_at.isoformat() if row.checked_at else None}


def _place_json(db, p, row=None) -> dict:
    from app.config import get_settings
    from app.pipeline import place_facts, place_reports
    row = row or place_facts.latest(db, p.key)
    base = _SITE.rstrip("/")
    out = {"place": {"key": p.key, "name": p.name("en"), "level": ("country", "area", "district")[p.level],
                     "iso3": p.iso3, "url": base + p.path, "api": base + "/api/v1/ort/" + p.path[len("/ort/"):]},
           "facts": None, "version": None, "reports": {}, "license": LICENSE_NOTE}
    if row is not None:
        out["facts"] = _api_sheet(row, get_settings().api_include_acled)
        out["version"] = _version_meta(row)
    for lang in ("de", "en"):
        r = place_reports.report_for(db, p.key, lang)
        if r is not None:
            out["reports"][lang] = {"text": r.text, "created_at": r.created_at.isoformat() if r.created_at else None,
                                    "model": r.model, "facts_version": r.facts_id,
                                    "label": "AI-generated (Anthropic Claude) from the facts version given; "
                                             "check figures against 'facts'."}
    return out


LICENSE_NOTE = ("Figures come from the sources named in each indicator, under their terms; cite them and "
                "Crisis in Data with the version date. Our own texts and the compilation: "
                "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). See /presse.")


@app.get("/api/v1")
def api_index():
    base = _SITE.rstrip("/")
    return JSONResponse({"name": "Crisis in Data API", "version": 1, "docs": base + "/presse",
                         "endpoints": {"places": base + "/api/v1/orte?level=&iso3=&q=",
                                       "place": base + "/api/v1/ort/{iso3}[/{area}[/{district}]]",
                                       "history": base + "/api/v1/ort/{...}/verlauf",
                                       "version": base + "/api/v1/ort/{...}/version/{id}",
                                       "check": base + "/api/v1/check?q=12+million&crisis="},
                         "license": LICENSE_NOTE}, headers=API_HEADERS)


@app.get("/api/v1/orte")
def api_places(level: Optional[int] = None, iso3: str = "", q: str = ""):
    from app import places
    db = get_db()
    try:
        rows = places.search(db, q[:80], "en", limit=200) if q.strip() else places.index(db)
        if level in (0, 1, 2):
            rows = [p for p in rows if p.level == level]
        if iso3:
            rows = [p for p in rows if p.iso3 == iso3.upper()[:3]]
        base = _SITE.rstrip("/")
        data = [{"key": p.key, "name": p.name("en"), "name_de": p.name("de"),
                 "level": ("country", "area", "district")[p.level], "iso3": p.iso3,
                 "url": base + p.path, "api": base + "/api/v1/ort/" + p.path[len("/ort/"):]} for p in rows]
    finally:
        db.close()
    return JSONResponse({"count": len(data), "places": data}, headers=API_HEADERS)


@app.get("/api/v1/ort/{rest:path}/verlauf")
def api_place_history(rest: str):
    from app.models import PlaceFacts
    db = get_db()
    try:
        p = _place_or_404(db, rest)
        rows = db.scalars(select(PlaceFacts).where(PlaceFacts.place_key == p.key)
                          .order_by(PlaceFacts.valid_from.desc(), PlaceFacts.id.desc())).all()
        data = [_version_meta(r) for r in rows]
    finally:
        db.close()
    return JSONResponse({"key": p.key, "versions": data}, headers=API_HEADERS)


@app.get("/api/v1/ort/{rest:path}/version/{vid}")
def api_place_version(rest: str, vid: int):
    from app.models import PlaceFacts
    db = get_db()
    try:
        p = _place_or_404(db, rest)
        row = db.get(PlaceFacts, vid)
        if row is None or row.place_key != p.key:
            raise HTTPException(status_code=404)
        out = _place_json(db, p, row)
    finally:
        db.close()
    return JSONResponse(out, headers=API_HEADERS)


@app.get("/api/v1/ort/{rest:path}")
def api_place(rest: str):
    db = get_db()
    try:
        out = _place_json(db, _place_or_404(db, rest))
    finally:
        db.close()
    return JSONResponse(out, headers=API_HEADERS)


def _csv_rows(sheet: dict) -> list:
    """Fact sheet, flat: indicator, part, name, period, value, unit, source."""
    rows = []
    for key, ind in sheet.get("indicators", {}).items():
        src = ind.get("source", "")
        period = "/".join(x for x in (ind.get("period") or []) if x) or str(ind.get("as_of") or ind.get("year") or "")
        if key == "violence":
            for m in ind["monthly"]:
                for f in ("events", "fatalities", "civilian_targeting_fatalities"):
                    rows.append((key, f, "", m["month"], m[f], "count", src))
        elif key == "violence_by_area":
            for it in ind["items"]:
                rows.append((key, "fatalities", it["name"], period, it["fatalities"], "people", src))
        elif key == "food_security":
            for f in ("population_analysed", "phase3_plus", "phase5"):
                rows.append((key, f, "", period, ind[f], "people", src))
            for ph, val in ind["phases"].items():
                rows.append((key, f"phase{ph}", "", period, val, "people", src))
        elif key in ("internally_displaced", "people_in_need", "refugees_abroad"):
            rows.append((key, "people", "", period, ind["people"], "people", src))
            for it in ind.get("sectors", []) + ind.get("by_country_of_asylum", []):
                rows.append((key, "people", it["name"], period, it["people"], "people", src))
        elif key == "appeal_funding":
            for y in ind["years"]:
                rows.append((key, "required_usd", "", y["year"], y["required_usd"], "USD", src))
                rows.append((key, "funded_usd", "", y["year"], y["funded_usd"], "USD", src))
        elif key == "weather_disasters":
            for it in ind["items"]:
                rows.append((key, it["type"], it["name"], it["date"], 1, "event", src))
    return rows


@app.get("/ort/{rest:path}/daten.json")
def place_json_download(rest: str):
    db = get_db()
    try:
        p = _place_or_404(db, rest)
        out = _place_json(db, p)
    finally:
        db.close()
    import json as _json
    name = "crisisindata-" + p.path[len("/ort/"):].replace("/", "-") + ".json"
    return Response(_json.dumps(out, ensure_ascii=False, indent=1), media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', **API_HEADERS})


@app.get("/ort/{rest:path}/daten.csv")
def place_csv_download(rest: str):
    import csv as _csv
    import io as _io
    db = get_db()
    try:
        p = _place_or_404(db, rest)
        out = _place_json(db, p)
    finally:
        db.close()
    buf = _io.StringIO()
    w = _csv.writer(buf)
    ver = out["version"] or {}
    w.writerow(["place", "indicator", "measure", "name", "period", "value", "unit", "source", "version_valid_from"])
    for r in _csv_rows(out["facts"] or {}):
        w.writerow([p.key, *r, ver.get("valid_from", "")])
    if (out["facts"] or {}).get("omitted"):
        w.writerow([p.key, "violence", "omitted", "", "", "", "", out["facts"]["omitted"]["violence"], ""])
    name = "crisisindata-" + p.path[len("/ort/"):].replace("/", "-") + ".csv"
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', **API_HEADERS})


@app.get("/ort/{rest:path}", response_class=HTMLResponse)
def place_page(request: Request, rest: str):
    from app import places
    from app.pipeline import place_facts, place_reports
    lang = i18n.lang_of(request)
    db = get_db()
    try:
        p = _place_or_404(db, rest)
        if p.level == 0 and p.crisis:
            return RedirectResponse(i18n.prefixed("/lage/" + p.crisis.slug, lang), status_code=302)
        d = places.page(db, p, lang)
        try:
            d["version"] = place_facts.latest(db, p.key)
        except Exception:
            db.rollback()
            d["version"] = None
        d["report"] = place_reports.report_for(db, p.key, lang)
        d["report_outdated"] = bool(d["report"] and d["version"] and d["report"].facts_id != d["version"].id)
        d["lang_name"] = places.country_name(p.iso3, lang)
        d["satellite_link"] = places.satellite_link(p, lang)
    finally:
        db.close()
    return templates.TemplateResponse(request, "place.html", d)


def climate_page(request: Request):
    from app import climate
    db = get_db()
    try:
        d = climate.page(db, i18n.lang_of(request))
    finally:
        db.close()
    return templates.TemplateResponse(request, "climate.html", d)


@app.get("/lage/{slug}/daten.csv")
def crisis_csv(slug: str):
    import csv
    import io
    from app import climate, data
    c = climate.META if _is_climate(slug) else _conflict_or_404(slug)
    db = get_db()
    try:
        rows = climate.export_rows(db) if c is climate.META else data.export_rows(db, c.code)
    finally:
        db.close()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["konflikt", "datensatz", "kennzahl", "gebiet", "wert", "einheit", "von", "bis", "quelle", "quelle_url"])
    for r in rows:
        w.writerow([r.conflict, r.dataset, r.indicator, r.admin1, r.value, r.unit,
                    r.period_start.isoformat() if r.period_start else "", r.period_end.isoformat() if r.period_end else "",
                    r.source, r.source_url or ""])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="crisisindata-{c.slug}.csv"'})


@app.get("/api/lage/{slug}/points")
def crisis_points(slug: str, days: int = 30):
    """Map points: single ACLED events per place (only with ACLED API access), otherwise ACLED figures per district
    from HDX HAPI for the last three months."""
    from app.lage_data import district_map, event_points
    if _is_climate(slug):
        from app import climate
        db = get_db()
        try:
            pts = climate.disaster_points(db)
        finally:
            db.close()
        return JSONResponse({"conflict": climate.CODE, "mode": "disasters", "center": list(climate.META.map_center),
                             "zoom": climate.META.map_zoom, "attribution": "ReliefWeb (UN OCHA)", "points": pts})
    c = _conflict_or_404(slug)
    days = max(1, min(int(days), 90))
    db = get_db()
    try:
        pts = event_points(db, c.code, days=days)
        if pts:
            body = {"mode": "events", "days": days, "attribution": "ACLED (acleddata.com)", "points": pts[:1500]}
        else:
            dm = district_map(db, c.code)
            body = {"mode": "districts", "since": dm["since"].isoformat() if dm["since"] else None,
                    "until": dm["until"].isoformat() if dm["until"] else None,
                    "attribution": "ACLED via HDX HAPI" + (f", {dm['attribution']}" if dm.get("attribution") else ""),
                    "points": dm["points"]}
    finally:
        db.close()
    return JSONResponse({"conflict": c.code, "center": list(c.map_center), "zoom": c.map_zoom, **body})


@app.get("/lage")
def lage_redirect(request: Request):
    return RedirectResponse(i18n.prefixed("/", i18n.lang_of(request)), status_code=301)


@app.get("/sitemap.xml")
def sitemap_xml():
    from app.seo import build_sitemap, collect_entries
    db = get_db()
    try:
        xml = build_sitemap(collect_entries(db))
    finally:
        db.close()
    return Response(content=xml, media_type="application/xml",
                    headers={"Cache-Control": "public, max-age=3600"})


METHODIK_STAND = "Dezember 2026"


@app.get("/presse", response_class=HTMLResponse)
def presse(request: Request):
    return templates.TemplateResponse(request, "presse.html", {})


@app.get("/check", response_class=HTMLResponse)
def numcheck_page(request: Request, q: str = "", crisis: str = ""):
    """Number check: where a figure quoted in an article could come from."""
    from app import numcheck
    code = crisis.upper() if crisis.upper() in dict(numcheck.crises()) else ""
    result = None
    if q.strip():
        db = get_db()
        try:
            result = numcheck.check(db, q[:80], code or None)
        finally:
            db.close()
    return templates.TemplateResponse(request, "numcheck.html", {
        "q": q[:80], "crisis": code, "crises": numcheck.crises(), "result": result, "nc": numcheck,
    })


@app.get("/api/v1/check")
def api_numcheck(q: str = "", crisis: str = ""):
    from app import numcheck
    code = crisis.upper() if crisis.upper() in dict(numcheck.crises()) else None
    db = get_db()
    try:
        result = numcheck.check(db, q[:80], code)
    finally:
        db.close()
    body = numcheck.as_json(result)
    body["license"] = LICENSE_NOTE
    return JSONResponse(body, status_code=200 if result["figure"] else 400, headers=API_HEADERS)


@app.get("/bildzeuge", response_class=HTMLResponse)
def bildzeuge_page(request: Request):
    """Satellite images before and after; the page works entirely in the browser."""
    return templates.TemplateResponse(request, "bildzeuge.html", {})


@app.get("/redact", response_class=HTMLResponse)
def redact_page(request: Request):
    """Remove metadata and hide parts of a picture; the page works entirely in the browser."""
    return templates.TemplateResponse(request, "redact.html", {})


# ─── Assay (a service of its own, see app/assay_proxy.py) ──────────────────────
def _assay_upstream() -> str:
    from app.config import get_settings
    upstream = get_settings().assay_upstream
    if not upstream:
        raise HTTPException(404)
    return upstream


@app.get("/assay", include_in_schema=False)
def assay_slash():
    return RedirectResponse("/assay/", status_code=308)


@app.get("/assay/", response_class=HTMLResponse)
async def assay_page(request: Request):
    """Check pictures and videos: the Assay tool inside the website's layout."""
    tool = await assay_proxy.tool_html(_assay_upstream())
    return templates.TemplateResponse(request, "assay.html", {"tool": tool}, status_code=200 if tool else 503)


@app.api_route("/assay/{rest:path}", methods=["GET", "HEAD", "POST"], include_in_schema=False)
async def assay_forward(request: Request, rest: str):
    upstream = _assay_upstream()
    if not assay_proxy.is_proxied(request.url.path):
        raise HTTPException(404)
    return await assay_proxy.forward(request, upstream)


CUSTODY_LINKS = {
    "repo": "https://gitlab.com/privacy-and-activism/custody",
    "releases": "https://gitlab.com/privacy-and-activism/custody/-/releases",
    "issues": "https://gitlab.com/privacy-and-activism/custody/-/issues",
    "support_email": "custody@torstenalbrecht.com",
    "amo": "https://addons.mozilla.org/en-US/firefox/addon/custody-evidence-capture/",   # after approval: https://addons.mozilla.org/firefox/addon/<slug>/
}


@app.get("/custody", response_class=HTMLResponse)
def custody(request: Request):
    return templates.TemplateResponse(request, "custody.html", {"custody_links": CUSTODY_LINKS})


@app.get("/custody/support", response_class=HTMLResponse)
def custody_support(request: Request):
    return templates.TemplateResponse(request, "custody_support.html", {"custody_links": CUSTODY_LINKS})


@app.get("/custody/privacy", response_class=HTMLResponse)
def custody_privacy(request: Request):
    return templates.TemplateResponse(request, "custody_privacy.html", {"custody_links": CUSTODY_LINKS})


@app.get("/methodik", response_class=HTMLResponse)
def methodik(request: Request):
    return templates.TemplateResponse(request, "methodik.html", {"methodik_stand": METHODIK_STAND})


@app.get("/admin", include_in_schema=False)
def admin_root():
    return RedirectResponse("/admin/health", status_code=302)


@app.get("/admin/health", response_class=HTMLResponse)
def admin_health(request: Request):
    from app.health import build_report
    db = get_db()
    try:
        rep = build_report(db)
    finally:
        db.close()
    return templates.TemplateResponse(request, "admin_health.html", {"rep": rep})


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/feed/einordnung.rss", response_class=Response)
def feed_briefs(lang: str = "en", region: str = ""):
    """Weekly analysis as RSS: lang=de|en, region=<slug> (empty = all crises). Only with AI_TEXTS."""
    from app import climate, conflicts
    from app.config import get_settings
    if not get_settings().ai_texts:
        raise HTTPException(status_code=404)
    from app.models import Brief
    from app.seo import SITE
    lang = lang if lang in i18n.LANGS else i18n.DEFAULT

    def _crisis(key):
        if key and key.lower() in (climate.SLUG, climate.CODE.lower()):
            return climate.META
        return conflicts.get(key) if key else None

    c = _crisis(region)
    db = get_db()
    try:
        stmt = select(Brief).where(Brief.lang == lang).order_by(Brief.week_start.desc(), Brief.conflict).limit(30)
        if c:
            stmt = stmt.where(Brief.conflict == c.code)
        rows = list(db.scalars(stmt))
    finally:
        db.close()
    base = SITE + i18n.PREFIXES[lang]
    items = ""
    for b in rows:
        bc = _crisis(b.conflict)
        if bc is None:
            continue
        url = f"{base}/lage/{bc.slug}#brief-h"
        title = f"{bc.text('title', lang)}: {i18n.text('brief.week', lang, date=i18n.fmt_date_long(b.week_start, lang))}"
        pub = b.week_start.strftime("%a, %d %b %Y 06:00:00 +0000")
        guid = f"{url}-{b.week_start.isoformat()}"
        items += (f"  <item><title>{_rss_escape(title)}</title><link>{_rss_escape(url)}</link>"
                  f"<guid isPermaLink=\"false\">{_rss_escape(guid)}</guid><pubDate>{pub}</pubDate>"
                  f"<description>{_rss_escape(b.text)}</description></item>\n")
    scope = c.text("title", lang) if c else ("alle Krisen" if lang == "de" else "all crises")
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>\n'
           f"  <title>{_rss_escape('Crisis in Data: ' + scope)}</title>\n  <link>{base}</link>\n"
           f"  <description>{_rss_escape(str(i18n.text('brief.title', lang)))}</description>\n"
           f"  <language>{lang}</language><ttl>720</ttl>\n{items}</channel></rss>")
    return Response(content=xml, media_type="application/rss+xml; charset=utf-8")


@app.get("/.well-known/atproto-did", response_class=PlainTextResponse)
def atproto_did():
    """Bluesky verification of the domain as a handle (alternatively via DNS TXT _atproto)."""
    from app.config import get_settings
    did = get_settings().bluesky_did_ok
    if not did:
        raise HTTPException(status_code=404, detail="not configured")
    return PlainTextResponse(did)


def _pgp_public_key() -> Optional[str]:
    """Public PGP key from PGP_KEY_FILE. Only ever serves a *public* block:
    a private key put there by mistake is never served."""
    from app.config import get_settings
    try:
        with open(get_settings().pgp_key_file, "r", encoding="utf-8") as fh:
            txt = fh.read(200_000)
    except OSError:
        return None
    if "BEGIN PGP PUBLIC KEY BLOCK" not in txt or "PRIVATE KEY" in txt:
        return None
    return txt


@app.get("/pgp.asc")
def pgp_asc():
    key = _pgp_public_key()
    if not key:
        raise HTTPException(status_code=404, detail="not configured")
    return Response(key, media_type="application/pgp-keys",
                    headers={"Content-Disposition": 'inline; filename="crisisindata-pgp.asc"'})


@app.get("/hinweis", response_class=HTMLResponse)
def hinweis(request: Request):
    if not _leaks()["on"]:
        return RedirectResponse("/kontakt", status_code=302)
    return templates.TemplateResponse(request, "hinweis.html", {
        "on_onion": (request.headers.get("host") or "").split(":")[0].endswith(".onion"),
    })


@app.get("/kontakt", response_class=HTMLResponse)
def kontakt(request: Request):
    from app.config import get_settings
    cfg = get_settings()
    return templates.TemplateResponse(request, "kontakt.html", {
        "pgp_available": _pgp_public_key() is not None,
        "pgp_fingerprint": cfg.pgp_fingerprint_ok,
        "signal_link": cfg.signal_link,
        "signal_username": cfg.signal_username.strip(),
        "contact_email": cfg.contact_email,
    })


@app.get("/impressum", response_class=HTMLResponse)
def impressum(request: Request):
    from app.config import get_settings
    return templates.TemplateResponse(request, "impressum.html", {"contact_email": get_settings().contact_email})


@app.get("/datenschutz", response_class=HTMLResponse)
def datenschutz(request: Request):
    from app.config import get_settings
    return templates.TemplateResponse(request, "datenschutz.html", {"contact_email": get_settings().contact_email})


@app.get("/admin/statistik", response_class=HTMLResponse)
def admin_statistik(request: Request, tage: int = 30):
    tage = tage if tage in (7, 14, 30, 90, 365) else 30
    _flush_stats()                      # write the current counters first
    db = get_db()
    try:
        rep = stats.report(db, tage)
    finally:
        db.close()
    rep["max_views"] = max([d["views"] for d in rep["daily"]] + [1])
    rep["max_page"] = max([v for _, v in rep["pages"]] + [1])
    return templates.TemplateResponse(request, "admin_statistik.html", {"r": rep, "tage": tage})


def _rss_escape(text: str) -> str:
    t = text or ""
    t = t.replace("&", "&amp;")
    t = t.replace("<", "&lt;")
    t = t.replace(">", "&gt;")
    t = t.replace('"', "&quot;")
    t = t.replace("'", "&apos;")
    return t


@app.get("/robots.txt")
def robots_txt():
    from app.seo import SITE
    return PlainTextResponse(
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin/\n\n"
        f"Sitemap: {SITE}/sitemap.xml\n"
    )


@app.exception_handler(404)
async def not_found(request: Request, exc):
    """Own 404 page for browsers; API and files still get JSON or text."""
    accept = request.headers.get("accept", "")
    path = request.url.path
    if "text/html" in accept and not path.startswith(("/api", "/admin", "/static", "/feed")):
        return templates.TemplateResponse(request, "error.html", {"status": 404}, status_code=404)
    detail = getattr(exc, "detail", None) or "Not Found"
    return JSONResponse({"detail": detail}, status_code=404)
