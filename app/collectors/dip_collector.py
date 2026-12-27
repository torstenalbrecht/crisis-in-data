"""Bundestag (DIP): activities related to one of the crises watched.

Speeches, minor/major interpellations, motions, recommendations for a decision ... from
https://search.dip.bundestag.de/api/v1/aktivitaet. An activity is relevant if its title,
its proceeding or its keywords (descriptors) mention one of the conflicts watched
(app/conflicts.py). Region = conflict detected (with both: overarching).
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from app import conflicts
from app.collectors.base import BaseCollector, RawItem
from app.config import get_settings

logger = logging.getLogger(__name__)
DIP_BASE_URL = "https://search.dip.bundestag.de/api/v1"


class DIPCollector(BaseCollector):
    source_name = "bundestag_dip"

    def __init__(self, lookback_days: Optional[int] = None, client: Optional[httpx.Client] = None, settings=None):
        self.settings = settings or get_settings()
        self.lookback_days = lookback_days or self.settings.dip_lookback_days
        self._client = client

    def collect(self) -> list:
        if not self.settings.dip_api_key:
            logger.warning("DIP_API_KEY is missing.")
            return []
        start = (datetime.now(timezone.utc) - timedelta(days=self.lookback_days)).date()
        items = []
        client = self._client or httpx.Client(timeout=30)
        try:
            cursor = None
            for _ in range(max(1, self.settings.dip_max_pages)):
                params = {"apikey": self.settings.dip_api_key, "f.datum.start": start.isoformat(), "format": "json"}
                if cursor:
                    params["cursor"] = cursor
                resp = client.get(f"{DIP_BASE_URL}/aktivitaet", params=params)
                resp.raise_for_status()
                payload = resp.json()
                docs = payload.get("documents", [])
                for entry in docs:
                    item = self._parse_entry(entry)
                    if item:
                        items.append(item)
                new_cursor = payload.get("cursor")
                if not docs or not new_cursor or new_cursor == cursor:
                    break
                cursor = new_cursor
        except Exception:
            logger.exception("DIP retrieval failed")
        finally:
            if self._client is None:
                client.close()
        logger.info("DIP: %d activities related to a conflict", len(items))
        return items

    @staticmethod
    def haystack(entry: dict) -> str:
        parts = [entry.get("titel", ""), entry.get("vorgangstyp", "")]
        for v in entry.get("vorgangsbezug") or []:
            if isinstance(v, dict):
                parts.append(v.get("titel", ""))
        for d in entry.get("deskriptor") or []:
            if isinstance(d, dict):
                parts.append(d.get("name", ""))
        return " ".join(p for p in parts if p)

    def _parse_entry(self, entry: dict) -> Optional[RawItem]:
        found = conflicts.detect(self.haystack(entry))
        if not found:
            return None
        fundstelle = entry.get("fundstelle", {}) or {}
        published = self._parse_date(fundstelle.get("datum") or entry.get("datum"))
        if not published:
            return None
        text = entry.get("titel", "")
        tags = [d.get("name") for d in entry.get("deskriptor") or [] if isinstance(d, dict) and d.get("name")]
        if tags:   # store the keywords too: often only they mention the conflict, not the title
            text += "\nSchlagworte: " + ", ".join(tags[:12])
        return RawItem(
            source=self.source_name, source_id=str(entry.get("id")),
            channel_or_account=f"Bundestag: {entry.get('aktivitaetsart', 'Aktivitaet')}",
            author_display_name=None, text=text,
            url=fundstelle.get("pdf_url") or fundstelle.get("url"),
            published_at=published, bundesland=found[0] if len(found) == 1 else None,
        )

    @staticmethod
    def _parse_date(value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
        except ValueError:
            return None
