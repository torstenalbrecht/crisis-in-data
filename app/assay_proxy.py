"""Assay on crisisindata.org: the app renders the page /assay/ itself inside the website's layout and inserts the
tool that Assay serves at /assay/embed. The app forwards scripts, styles and the analysis (/assay/static/...,
/assay/api/...) to the Assay service (docker-compose: assay-gateway).

So the Cloudflare Tunnel needs no path rule of its own. Request and response are streamed so that uploads
up to Assay's limit (95 MB) don't end up in the app's memory. Assay itself stays without internet access;
the app only reaches the gateway. Assay sets the response headers (CSP etc.), not the app.
"""
from __future__ import annotations

import asyncio
import time

import httpx
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response, StreamingResponse

PREFIX = "/assay"
# Connection-specific headers must not be passed on (RFC 9110, 7.6.1)
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
       "transfer-encoding", "upgrade", "host"}

_clients: dict = {}       # one client per event loop (uvicorn has one; tests start several)


PROXIED = ("static/", "api/")        # everything else under /assay/ only exists as a page of the website
EMBED_TTL = 60                       # seconds; the tool only changes with a new Assay version
_embed: dict = {}


def is_proxied(path: str) -> bool:
    rest = path[len(PREFIX) + 1:] if path.startswith(PREFIX + "/") else None
    return rest is not None and rest.startswith(PROXIED)


async def tool_html(upstream: str) -> str | None:
    """The tool from Assay without its page layout, cached briefly. None if Assay does not respond."""
    hit = _embed.get(upstream)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    try:
        r = await client().get(upstream.rstrip("/") + PREFIX + "/embed")
    except httpx.HTTPError:
        return None
    if r.status_code != 200 or not r.text.lstrip().startswith('<div class="as"'):
        return None
    _embed[upstream] = (time.monotonic() + EMBED_TTL, r.text)
    return r.text


def client() -> httpx.AsyncClient:
    loop = asyncio.get_running_loop()
    c = _clients.get(loop)
    if c is None or c.is_closed:
        for old in [k for k in _clients if k.is_closed()]:
            del _clients[old]
        # upload up to 300 s (Assay: ASSAY_UPLOAD_TIMEOUT), analysis up to 80 s; Cloudflare gives up after ~100 s
        c = _clients[loop] = httpx.AsyncClient(timeout=httpx.Timeout(connect=5, read=120, write=320, pool=10),
                                               follow_redirects=False)
    return c


async def forward(request: Request, upstream: str) -> Response:
    url = upstream.rstrip("/") + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    headers = [(k, v) for k, v in request.headers.raw if k.decode("latin-1").lower() not in HOP]
    body = request.stream() if request.method not in ("GET", "HEAD") else None
    http = client()
    req = http.build_request(request.method, url, headers=headers, content=body)
    try:
        upstream_resp = await http.send(req, stream=True)
    except httpx.HTTPError:
        return PlainTextResponse("Assay is not reachable right now. Please try again in a minute.", 502,
                                 headers={"Cache-Control": "no-store"})
    out = {k: v for k, v in upstream_resp.headers.items() if k.lower() not in HOP}
    return StreamingResponse(upstream_resp.aiter_raw(), status_code=upstream_resp.status_code, headers=out,
                             background=BackgroundTask(upstream_resp.aclose))
