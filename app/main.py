"""Crisis in Data: Webanwendung (oeffentliche Datenseiten, Feed, CSV, Admin-Status)."""
import hashlib
import logging
import os
import secrets
import socket
import time
from collections import defaultdict
from typing import Optional

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from app import i18n, stats
from app.db import SessionLocal

logger = logging.getLogger(__name__)

app = FastAPI(title="Crisis in Data")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
i18n.install(templates)
from app import charts as _charts  # noqa: E402
_charts.install(templates)
# Innerste Schicht: entfernt /en vor dem Routing. Die aeusseren Middlewares (Admin-Schutz, Statistik ...) sehen
# den echten Pfad, die Statistik zaehlt deutsche und englische Seiten also getrennt.
app.add_middleware(i18n.LangMiddleware)


def _static_version() -> str:
    """Inhalt der Stylesheet-Datei als Cache-Buster (?v=...) -- Cloudflare/Browser
    laden nach jedem Deploy mit neuem CSS automatisch die neue Datei."""
    # Inhalts-Hash statt Aenderungszeit: mtime bleibt beim Entpacken/Docker-COPY oft alt oder gleich
    try:
        h = hashlib.sha1()
        for name in ("app/static/site.css", "app/static/site.js"):
            with open(name, "rb") as f:
                h.update(f.read())
        return h.hexdigest()[:10]
    except OSError:
        return "0"


templates.env.globals["static_v"] = _static_version()


def _social() -> dict:
    """Social-Profile fuer Footer (rel="me") und <meta name="fediverse:creator">."""
    from app.config import get_settings
    c = get_settings()
    return {"mastodon": c.mastodon_link, "bluesky": c.bluesky_link, "creator": c.fediverse_creator_ok}


templates.env.globals["social"] = _social


def _leaks() -> dict:
    """GlobaLeaks-Briefkasten fuer Kopfzeile, Startseite, Kontakt und /hinweis."""
    from app.config import get_settings
    c = get_settings()
    return {"url": c.globaleaks_link, "onion": c.globaleaks_onion_link,
            "on": bool(c.globaleaks_link or c.globaleaks_onion_link)}


templates.env.globals["leaks"] = _leaks


def _http_url(u) -> bool:
    """Links aus fremden Daten nur ausgeben, wenn sie http(s) sind -- kein javascript: o. ae."""
    return isinstance(u, str) and u.lower().startswith(("https://", "http://"))


templates.env.globals["http_url"] = _http_url


def _source_repo_url() -> str:
    from app.config import get_settings
    u = (get_settings().source_repo_url or "").strip()
    return u if _http_url(u) else ""


templates.env.globals["source_repo_url"] = _source_repo_url


def _crises() -> list:
    """Beobachtete Krisen in fester Reihenfolge (Navigation), die Klimakrise zuletzt."""
    from app import climate, conflicts
    return [conflicts.get(c) for c in conflicts.enabled_codes()] + ([climate.META] if climate.enabled() else [])


templates.env.globals["crises"] = _crises

from app.seo import SITE as _SITE  # noqa: E402
templates.env.globals["site_url"] = _SITE   # oeffentliche Adresse (SITE_URL) fuer canonical/og im Layout

ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "")
# Ohne ADMIN_SECRET und ohne Cloudflare Access bleibt /admin GESPERRT. Nur fuer die lokale
# Entwicklung (und die Tests) laesst sich das mit ADMIN_ALLOW_OPEN=1 bewusst abschalten.
ADMIN_ALLOW_OPEN = os.environ.get("ADMIN_ALLOW_OPEN", "").lower() in ("1", "true", "yes")

LOGIN_WINDOW = 15 * 60
LOGIN_MAX_FAILS = 10
_login_fails: dict = defaultdict(list)


# ── Herkunft einer Anfrage ──────────────────────────────────────────────────
# Der Tor-Container leitet Besucher direkt an app:8000 weiter. Dort koennen sie JEDEN Header setzen
# (Host, CF-Connecting-IP, X-Forwarded-For). Ob eine Anfrage ueber Tor kam, entscheidet deshalb die
# Absender-IP der TCP-Verbindung (= IP des Tor-Containers), nie ein Header.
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
    """IP fuer Rate-Limits. Ueber Tor gibt es keine echte IP -- alle Tor-Besucher teilen sich einen Eimer."""
    if _via_tor(request):
        return "tor"
    return request.headers.get("CF-Connecting-IP") or (request.client.host if request.client else "?")


def _prune(store: dict, window: float, limit: int = 50000) -> None:
    """Rate-Limit-Speicher klein halten (sonst waechst er mit jeder gefaelschten IP)."""
    if len(store) <= limit:
        return
    cutoff = time.time() - window
    for k in [k for k, v in store.items() if not v or v[-1] < cutoff]:
        store.pop(k, None)
    if len(store) > limit:
        store.clear()


def _session_token(secret: str = None) -> str:
    """Wert des Admin-Cookies: aus dem Passwort abgeleitet, aber nie das Passwort selbst."""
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
        return True          # alte Clients / curl: kein Browser-CSRF moeglich
    from urllib.parse import urlparse
    host = request.headers.get("host", "").split(":")[0].lower()
    return (urlparse(origin).hostname or "").lower() == host


class AdminProtectionMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith("/admin"):
            return await call_next(request)
        # Der Tor-Dienst umgeht Cloudflare (und damit Access): Admin dort nicht ausliefern.
        if _via_tor(request) and os.environ.get("ALLOW_ADMIN_ONION") != "1":
            return HTMLResponse("Not found", status_code=404)
        # CSRF: schreibende Admin-Anfragen nur von der eigenen Seite (Browser setzen diese Header selbst)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not _same_origin(request):
            return HTMLResponse("Anfrage von fremder Seite abgelehnt.", status_code=403)
        # Nur ein *gueltig signiertes* Cloudflare-Access-Token gilt (siehe app/cf_access.py)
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
RATE_LIMIT_WINDOW = 60   # Sekunden
RATE_LIMIT_MAX    = 60   # Requests pro Fenster pro IP


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Nur API-Endpunkte limitieren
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


# ─── Security-HTTP-Headers ─────────────────────────────────────────────────
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"]  = "nosniff"
        response.headers["X-Frame-Options"]          = "DENY"
        response.headers["X-XSS-Protection"]         = "1; mode=block"
        response.headers["Referrer-Policy"]           = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"]        = "geolocation=(), microphone=(), camera=()"
        # Nur ueber Cloudflare erreichbar, daher kein HSTS noetig (CF macht das)
        # Alles kommt vom eigenen Server: keine Fremd-Skripte, keine CDNs
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        # Server-Header entfernen
        if "server" in response.headers: del response.headers["server"]
        return response


app.add_middleware(SecurityHeadersMiddleware)


# ─── Eigene Reichweitenmessung (kein Cookie, keine IP-Speicherung; siehe app/stats.py) ──────────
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
        except Exception:   # Messung darf nie eine Seite kaputt machen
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
<html lang="de"><head><meta charset="utf-8">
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
        response.delete_cookie("csrf_token")          # frueher lesbar und aus dem Passwort abgeleitet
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
            _lg.getLogger(__name__).warning("ADMIN_ALLOW_OPEN=1: Admin-Bereich ohne Anmeldung -- nur lokal verwenden!")
        elif not _cf.enabled():
            _lg.getLogger(__name__).warning("Weder ADMIN_SECRET noch Cloudflare Access gesetzt: /admin ist gesperrt.")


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
# OEFFENTLICHE SEITEN (Deutsch und Englisch, siehe app/i18n.py)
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
    return templates.TemplateResponse(request, "home.html", {"cards": cards})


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
        # Karte: Einzelereignisse, wenn ein ACLED-Zugang sie geliefert hat, sonst Kreiswerte aus HDX HAPI
        from app.lage_data import district_map
        d["map_events"] = bool(db.scalar(select(func.count(ConflictEvent.id)).where(ConflictEvent.conflict == c.code)))
        dm = {} if d["map_events"] else district_map(db, c.code)
        d["map_since"], d["map_until"] = dm.get("since"), dm.get("until")
        d["has_points"] = d["map_events"] or bool(dm.get("points"))
        d["fetched"] = max((f["collected"] for f in d["freshness"].values() if f["collected"]), default=None)
    finally:
        db.close()
    return templates.TemplateResponse(request, "crisis.html", d)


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
    """Kartenpunkte: ACLED-Einzelereignisse je Ort (nur mit ACLED-API-Zugang), sonst ACLED-Zahlen je Kreis
    aus HDX HAPI fuer die letzten drei Monate."""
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
def feed_briefs(lang: str = "de", region: str = ""):
    """Woechentliche Einordnung als RSS: lang=de|en, region=<slug> (leer = alle Krisen)."""
    from app import climate, conflicts
    from app.models import Brief
    from app.seo import SITE
    lang = lang if lang in i18n.LANGS else "de"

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
    """Bluesky-Verifizierung der Domain als Handle (alternativ per DNS-TXT _atproto)."""
    from app.config import get_settings
    did = get_settings().bluesky_did_ok
    if not did:
        raise HTTPException(status_code=404, detail="not configured")
    return PlainTextResponse(did)


def _pgp_public_key() -> Optional[str]:
    """Oeffentlicher PGP-Schluessel aus PGP_KEY_FILE. Liefert nur einen *oeffentlichen* Block aus:
    ein versehentlich abgelegter privater Schluessel wird nie ausgeliefert."""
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
    _flush_stats()                      # aktuelle Zaehler vorher wegschreiben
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
    """Eigene 404-Seite fuer Browser; API und Dateien bekommen weiter JSON bzw. Text."""
    accept = request.headers.get("accept", "")
    path = request.url.path
    if "text/html" in accept and not path.startswith(("/api", "/admin", "/static", "/feed")):
        return templates.TemplateResponse(request, "error.html", {"status": 404}, status_code=404)
    detail = getattr(exc, "detail", None) or "Not Found"
    return JSONResponse({"detail": detail}, status_code=404)
