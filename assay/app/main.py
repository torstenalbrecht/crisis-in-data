"""Web service. It keeps no state: a file is analysed within one request and deleted before the answer is sent."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import tempfile
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from . import config, ratelimit
from .analyze import AnalysisError, analyze

HERE = Path(__file__).parent
log = logging.getLogger("uvicorn.error")
templates = Jinja2Templates(directory=HERE / "templates")
app = FastAPI(title=config.TOOL, version=config.VERSION, docs_url=None, redoc_url=None, openapi_url=None)
router = APIRouter()

_uploads = 0
_slots = asyncio.Semaphore(config.MAX_ANALYSES)

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data: blob:; "
       "media-src blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if "/static/" in request.url.path:
        response.headers["Cache-Control"] = "no-cache"
    else:
        response.headers["Cache-Control"] = "no-store"
    return response


def problem(status: int, message: str, **extra: str) -> JSONResponse:
    return JSONResponse({"error": message}, status, headers=extra)


@router.get("/")
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"c": config, "base": config.BASE})


@router.get("/embed")
def embed(request: Request):
    """Only the tool, without the page frame, for crisisindata.org to place in its own layout.
    The page that embeds it loads static/tool.css and static/app.js and supplies the colours."""
    return templates.TemplateResponse(request, "_tool.html", {"c": config, "base": config.BASE})


@router.post("/api/analyze")
async def api_analyze(request: Request, mode: str = "even", frames: int = 12):
    """Raw file as request body. The file name is deliberately not sent."""
    global _uploads
    # Browsers send this header; it stops other sites from using visitors' browsers for uploads
    if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return problem(403, "Cross-site requests are not allowed.")
    limit = config.MAX_UPLOAD_MB * 1024 * 1024
    too_big = f"The file is larger than {config.MAX_UPLOAD_MB} MB."
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > limit:
        return problem(413, too_big)
    ok, wait = ratelimit.allow(ratelimit.client_key(request))
    if not ok:
        return problem(429, f"Too many files. Try again in {wait // 60 + 1} minutes.", **{"Retry-After": str(wait)})
    if _uploads >= config.MAX_UPLOADS:
        return problem(503, "The service is busy. Try again in a minute.", **{"Retry-After": "60"})

    _uploads += 1
    try:
        with tempfile.TemporaryDirectory(prefix="assay-") as tmp:
            workdir = Path(tmp)
            path, digest, size = workdir / "upload.bin", hashlib.sha256(), 0
            async with asyncio.timeout(config.UPLOAD_TIMEOUT):
                with path.open("wb") as f:
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > limit:
                            return problem(413, too_big)
                        digest.update(chunk)
                        f.write(chunk)
            if not size:
                return problem(400, "The file is empty.")
            async with _slots:
                result = await run_in_threadpool(analyze, path, digest.hexdigest(), mode, frames, workdir)
        return result | {"version": config.VERSION}
    except AnalysisError as e:
        return problem(422, str(e))
    except TimeoutError:
        return problem(408, "The upload took too long.")
    except ClientDisconnect:
        return problem(400, "The upload was interrupted.")
    except Exception as e:  # never log names or contents, only the kind of error
        log.error("analysis failed: %s", type(e).__name__)
        return problem(500, "The analysis failed. The file may be damaged.")
    finally:
        _uploads -= 1


@app.get("/healthz")
def healthz():
    return {"ok": True, "version": config.VERSION}


app.mount(f"{config.BASE}/static", StaticFiles(directory=HERE / "static"), name="static")
app.include_router(router, prefix=config.BASE)
if config.BASE:
    app.add_api_route(config.BASE, lambda: RedirectResponse(f"{config.BASE}/"), include_in_schema=False)
