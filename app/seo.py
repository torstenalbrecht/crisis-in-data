"""Sitemap: URL-Sammlung (DB) und XML-Erzeugung (rein funktional, testbar).

Google wertet nur <loc> und ein *korrektes* <lastmod> aus (priority/changefreq werden ignoriert).
Deshalb steht lastmod nur dort, wo wir eine echte Aenderungszeit kennen.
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
MAX_URLS = 50_000  # Grenze des Sitemap-Protokolls
LANG_PREFIXES = ("",)   # nur Englisch, ohne Praefix (alte /en-Adressen leiten um)

# Oeffentliche Bereichsseiten. Zweiter Wert: Name der lastmod-Quelle (siehe collect_entries).
STATIC_PAGES = [
    ("/", "data"), ("/methodik", None), ("/presse", None), ("/kontakt", None), ("/impressum", None), ("/datenschutz", None),
    ("/bildzeuge", None), ("/custody", None), ("/custody/support", None), ("/custody/privacy", None),
]


def crisis_pages() -> list:
    """Je beobachtete Krise eine Seite /lage/<slug> (lastmod aus den Daten)."""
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
    """Erzeugt das Sitemap-XML (dedupliziert, auf MAX_URLS begrenzt)."""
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
    """Eine fehlende Tabelle/Abfrage darf die Sitemap nicht kippen."""
    try:
        return fn()
    except Exception:
        logger.exception("Sitemap: Abfrage fehlgeschlagen")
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
    """Ortsseiten fuer Laender (ohne die mit Krisenseite) und Gebiete; Kreise nicht, die waeren zu viele."""
    from app import places
    return [(p.path, "data") for p in places.index(db) if p.level == 1 or (p.level == 0 and not p.crisis)]
