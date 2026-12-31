"""Sitemap: collecting URLs (DB) and creating the XML (purely functional, testable).

Google only uses <loc> and a *correct* <lastmod> (priority/changefreq are ignored).
So lastmod is only given where we know a real modification time.
"""
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional
from xml.sax.saxutils import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

SITE = os.environ.get("SITE_URL", "https://crisisindata.org").rstrip("/")
MAX_URLS = 50_000  # limit of the sitemap protocol
LANG_PREFIXES = ("",)   # English only, without a prefix (old /en addresses redirect)

# Public section pages. Second value: name of the lastmod source (see collect_entries).
STATIC_PAGES = [
    ("/", "data"), ("/methodik", None), ("/presse", None), ("/kontakt", None), ("/impressum", None), ("/datenschutz", None),
    ("/bildzeuge", None), ("/custody", None), ("/custody/support", None), ("/custody/privacy", None),
    ("/redact", None),
    ("/check", None),
]


def crisis_pages() -> list:
    """One page /lage/<slug> per crisis watched (lastmod from the data)."""
    from app import climate, conflicts
    pages = [("/lage/" + conflicts.get(c).slug, "data") for c in conflicts.enabled_codes()]
    return pages + ([("/lage/" + climate.SLUG, "data")] if climate.enabled() else [])


@dataclass(frozen=True)
class Entry:
    path: str
    lastmod: Optional[date] = None


def _as_date(v) -> Optional[date]:
    if v is None:
        return None
    return v.date() if isinstance(v, datetime) else v


def build_sitemap(entries: list, site: str = SITE) -> str:
    """Creates the sitemap XML (deduplicated, limited to MAX_URLS)."""
    seen, rows = set(), []
    for e in entries:
        if e.path in seen:
            continue
        seen.add(e.path)
        lm = f"<lastmod>{e.lastmod.isoformat()}</lastmod>" if e.lastmod else ""
        rows.append(f"  <url><loc>{escape(site + e.path)}</loc>{lm}</url>")
        if len(rows) >= MAX_URLS:
            break
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


def _safe(db: Session, fn):
    """A missing table/query must not bring down the sitemap."""
    try:
        return fn()
    except Exception:
        logger.exception("Sitemap: query failed")
        db.rollback()
        return None


def collect_entries(db: Session) -> list:
    from app.models import HumanitarianIndicator
    lastmods = {"data": _as_date(_safe(db, lambda: db.scalar(select(func.max(HumanitarianIndicator.collected_at)))))}
    entries = []
    pages = STATIC_PAGES + crisis_pages() + [("/suche", None)] + (_safe(db, lambda: place_pages(db)) or [])
    for prefix in LANG_PREFIXES:
        entries += [Entry((prefix + path).rstrip("/") or "/", lastmods.get(src) if src else None)
                    for path, src in pages]
    return entries


def place_pages(db: Session) -> list:
    """Place pages for countries (without those that have a crisis page) and areas; not districts, there would be too many."""
    from app import places
    return [(p.path, "data") for p in places.index(db) if p.level == 1 or (p.level == 0 and not p.crisis)]
