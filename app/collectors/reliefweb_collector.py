"""ReliefWeb (UN OCHA): Lageberichte, Situation Reports und Appeals zu den beobachteten Krisen.

API v2: https://apidoc.reliefweb.int/ -- jede Anfrage braucht eine von ReliefWeb *freigegebene*
appname (RELIEFWEB_APPNAME). Seit November 2025 werden nicht beantragte Namen abgewiesen.

Die Berichte werden als normale Beitraege (Post, source="reliefweb") gespeichert: Sie laufen damit
als verlinkte Liste auf der Seite des Konflikts und als Material fuer die woechentliche Einordnung.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from app import conflicts
from app.collectors.base import BaseCollector, RawItem
from app.config import get_settings

logger = logging.getLogger(__name__)

RELIEFWEB_URL = "https://api.reliefweb.int/v2/reports"
PAGE_SIZE = 100
MAX_TEXT = 4000          # Berichte koennen sehr lang sein; fuer Suche/Zusammenfassung reicht der Anfang
FIELDS = ["title", "url", "url_alias", "date.created", "date.original", "source.shortname", "source.name",
          "primary_country.iso3", "format.name", "body"]


class ReliefWebCollector(BaseCollector):
    source_name = "reliefweb"

    def __init__(self, lookback_days: Optional[int] = None, client: Optional[httpx.Client] = None, settings=None):
        self.settings = settings or get_settings()
        self.lookback_days = lookback_days or self.settings.reliefweb_lookback_days
        self._client = client

    def collect(self) -> list:
        appname = (self.settings.reliefweb_appname or "").strip()
        if not appname:
            logger.warning("RELIEFWEB_APPNAME fehlt -- ReliefWeb wird uebersprungen (Name bei ReliefWeb beantragen).")
            return []
        since = datetime.now(timezone.utc) - timedelta(days=self.lookback_days)
        items = []
        client = self._client or httpx.Client(timeout=30)
        try:
            for code in conflicts.enabled_codes():
                c = conflicts.get(code)
                try:
                    items.extend(self._collect_country(client, appname, c, since))
                except Exception:
                    logger.exception("ReliefWeb-Abruf fuer %s fehlgeschlagen", code)
        finally:
            if self._client is None:
                client.close()
        logger.info("ReliefWeb: %d Berichte", len(items))
        return items

    def _collect_country(self, client: httpx.Client, appname: str, c, since: datetime) -> list:
        out = []
        offset = 0
        while offset < self.settings.reliefweb_max_reports:
            body = {
                "filter": {"operator": "AND", "conditions": [
                    {"field": "primary_country.iso3", "value": c.iso3.lower()},
                    {"field": "date.created", "value": {"from": since.strftime("%Y-%m-%dT%H:%M:%S+00:00")}},
                ]},
                "fields": {"include": FIELDS},
                "sort": ["date.created:desc"],
                "limit": PAGE_SIZE,
                "offset": offset,
            }
            resp = client.post(RELIEFWEB_URL, params={"appname": appname}, json=body)
            resp.raise_for_status()
            data = resp.json().get("data", [])
            for entry in data:
                item = self.parse_entry(entry, c.code)
                if item:
                    out.append(item)
            if len(data) < PAGE_SIZE:
                break
            offset += PAGE_SIZE
        return out

    @classmethod
    def parse_entry(cls, entry: dict, code: str) -> Optional[RawItem]:
        f = entry.get("fields") or {}
        title = (f.get("title") or "").strip()
        if not title:
            return None
        published = cls._parse_date((f.get("date") or {}).get("original") or (f.get("date") or {}).get("created"))
        if not published:
            return None
        sources = f.get("source") or []
        shortnames = [s.get("shortname") or s.get("name") for s in sources if isinstance(s, dict)]
        shortnames = [s for s in shortnames if s]
        fmt = ", ".join(x.get("name") for x in (f.get("format") or []) if isinstance(x, dict) and x.get("name"))
        body = (f.get("body") or "").strip()
        text = title + (f" [{fmt}]" if fmt else "") + ("\n\n" + body if body else "")
        return RawItem(
            source=cls.source_name,
            source_id=str(entry.get("id")),
            channel_or_account=f"ReliefWeb: {shortnames[0]}" if shortnames else "ReliefWeb",
            author_display_name=", ".join(shortnames[:3]) or None,
            text=text[:MAX_TEXT],
            url=f.get("url_alias") or f.get("url"),
            published_at=published,
            bundesland=code,
        )

    @staticmethod
    def _parse_date(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
