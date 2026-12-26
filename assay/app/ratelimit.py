"""Rate limit per client, in memory only.

The IP address is never stored: the key is an HMAC of it with a random value that
is regenerated at every start. Entries disappear once the window has passed.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections import deque

from fastapi import Request

from . import config

_SALT = secrets.token_bytes(32)
_hits: dict[str, deque] = {}


def client_key(request: Request) -> str:
    # Behind a Cloudflare Tunnel the real address is in CF-Connecting-IP. The service
    # must only be reachable through the tunnel, otherwise this header can be forged.
    ip = (request.headers.get("cf-connecting-ip")
          or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or (request.client.host if request.client else "unknown"))
    return hmac.new(_SALT, ip.encode(), hashlib.sha256).hexdigest()[:32]


def allow(key: str) -> tuple[bool, int]:
    """(allowed, seconds until free again)"""
    if config.RATE_LIMIT <= 0:
        return True, 0
    now = time.monotonic()
    for k in list(_hits):
        q = _hits[k]
        while q and now - q[0] > config.RATE_WINDOW:
            q.popleft()
        if not q:
            del _hits[k]
    q = _hits.setdefault(key, deque())
    if len(q) >= config.RATE_LIMIT:
        return False, int(config.RATE_WINDOW - (now - q[0])) + 1
    q.append(now)
    return True, 0


def reset() -> None:
    _hits.clear()
