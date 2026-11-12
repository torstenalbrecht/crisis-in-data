"""ACLED: georeferenzierte Konfliktereignisse (Kampfhandlungen, Luft-/Drohnenangriffe, Gewalt gegen Zivilisten).

Zugang: kostenloses myACLED-Konto (ACLED_EMAIL / ACLED_PASSWORD). Seit 2025 per OAuth:
  POST https://acleddata.com/oauth/token  (grant_type=password, client_id=acled) -> Bearer-Token (24 h)
  GET  https://acleddata.com/api/acled/read?country=...&event_date=von|bis&event_date_where=BETWEEN

Je Lauf werden die letzten ACLED_LOOKBACK_DAYS Tage neu geladen und per Upsert gespeichert: ACLED
ergaenzt und korrigiert Ereignisse nachtraeglich (Feld "timestamp"), aeltere Zeilen werden dabei
aktualisiert. Nutzungsbedingungen beachten: Rohdaten nicht weiterverbreiten, Quelle nennen.

    python -m app.collectors.acled_collector [--days 30]
"""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from app import conflicts
from app.config import get_settings
from app.upsert import upsert

logger = logging.getLogger(__name__)

TOKEN_URL = "https://acleddata.com/oauth/token"
READ_URL = "https://acleddata.com/api/acled/read"
PAGE_SIZE = 5000
FIELDS = ("event_id_cnty|event_date|disorder_type|event_type|sub_event_type|actor1|actor2|civilian_targeting|"
          "country|admin1|admin2|location|latitude|longitude|geo_precision|fatalities|notes|source|timestamp")
UPDATE_COLS = ("event_date", "disorder_type", "event_type", "sub_event_type", "actor1", "actor2",
               "civilian_targeting", "country", "admin1", "admin2", "location", "latitude", "longitude",
               "geo_precision", "fatalities", "notes", "source", "acled_timestamp", "collected_at")


class AcledError(RuntimeError):
    pass


class AcledCollector:
    source_name = "acled"

    def __init__(self, lookback_days: Optional[int] = None, client: Optional[httpx.Client] = None, settings=None):
        self.settings = settings or get_settings()
        self.lookback_days = lookback_days or self.settings.acled_lookback_days
        self._client = client

    # ── Abruf ─────────────────────────────────────────────────────────────────────
    def token(self, client: httpx.Client) -> str:
        resp = client.post(TOKEN_URL, data={
            "username": self.settings.acled_email, "password": self.settings.acled_password,
            "grant_type": "password", "client_id": "acled", "scope": "authenticated",
        })
        if resp.status_code >= 400:
            raise AcledError(f"ACLED-Anmeldung fehlgeschlagen (HTTP {resp.status_code})")
        tok = resp.json().get("access_token")
        if not tok:
            raise AcledError("ACLED-Anmeldung: kein access_token in der Antwort")
        return tok

    def fetch(self, today: Optional[date] = None) -> list:
        """Rohzeilen (dicts) aller aktivierten Konflikte im Zeitraum."""
        if not (self.settings.acled_email and self.settings.acled_password):
            logger.warning("ACLED_EMAIL/ACLED_PASSWORD fehlen -- ACLED wird uebersprungen.")
            return []
        today = today or datetime.now(timezone.utc).date()
        start = today - timedelta(days=self.lookback_days)
        client = self._client or httpx.Client(timeout=60)
        rows = []
        try:
            headers = {"Authorization": f"Bearer {self.token(client)}"}
            for code in conflicts.enabled_codes():
                for country in conflicts.get(code).acled_countries:
                    rows.extend(self._fetch_country(client, headers, country, start, today))
        finally:
            if self._client is None:
                client.close()
        return rows

    def _fetch_country(self, client, headers, country: str, start: date, end: date) -> list:
        out = []
        for page in range(1, self.settings.acled_max_pages + 1):
            resp = client.get(READ_URL, headers=headers, params={
                "_format": "json", "country": country,
                "event_date": f"{start.isoformat()}|{end.isoformat()}", "event_date_where": "BETWEEN",
                "fields": FIELDS, "limit": PAGE_SIZE, "page": page,
            })
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("success") is False or (payload.get("status") not in (None, 200)):
                raise AcledError(f"ACLED-Fehler fuer {country}: {payload.get('error') or payload.get('message')}")
            data = payload.get("data") or []
            out.extend(data)
            if len(data) < PAGE_SIZE:
                break
        logger.info("ACLED %s: %d Ereignisse", country, len(out))
        return out

    # ── Umwandeln und speichern ────────────────────────────────────────────────────
    @staticmethod
    def to_row(raw: dict) -> Optional[dict]:
        c = conflicts.by_acled_country(raw.get("country") or "")
        event_id = raw.get("event_id_cnty")
        try:
            event_date = date.fromisoformat(str(raw.get("event_date"))[:10])
        except ValueError:
            return None
        if not (c and event_id and raw.get("event_type")):
            return None
        return {
            "id": str(event_id)[:64],
            "conflict": c.code,
            "event_date": event_date,
            "disorder_type": _s(raw.get("disorder_type"), 64),
            "event_type": _s(raw.get("event_type"), 64),
            "sub_event_type": _s(raw.get("sub_event_type"), 128),
            "actor1": _s(raw.get("actor1"), 256),
            "actor2": _s(raw.get("actor2"), 256),
            "civilian_targeting": bool((raw.get("civilian_targeting") or "").strip()),
            "country": _s(raw.get("country"), 64),
            "admin1": _s(raw.get("admin1"), 128),
            "admin2": _s(raw.get("admin2"), 128),
            "location": _s(raw.get("location"), 256),
            "latitude": _f(raw.get("latitude")),
            "longitude": _f(raw.get("longitude")),
            "geo_precision": _i(raw.get("geo_precision")),
            "fatalities": _i(raw.get("fatalities")) or 0,
            "notes": raw.get("notes") or None,
            "source": raw.get("source") or None,
            "acled_timestamp": _i(raw.get("timestamp")),
            "collected_at": datetime.now(timezone.utc),
        }

    def store(self, db: Session, raws: list) -> int:
        from app.models import ConflictEvent
        rows = {}
        for raw in raws:
            r = self.to_row(raw)
            if r:
                rows[r["id"]] = r          # doppelte IDs innerhalb eines Abrufs: letzte gewinnt
        n = upsert(db, ConflictEvent, list(rows.values()), ["id"], UPDATE_COLS)
        db.commit()
        return n

    def run(self, db: Session) -> int:
        n = self.store(db, self.fetch())
        logger.info("ACLED: %d Ereignisse gespeichert/aktualisiert", n)
        return n


def _s(v, n: int) -> Optional[str]:
    v = (str(v).strip() if v is not None else "")
    return v[:n] or None


def _f(v) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _i(v) -> Optional[int]:
    try:
        return int(float(v)) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


if __name__ == "__main__":
    import argparse
    from app.db import SessionLocal
    ap = argparse.ArgumentParser(description="ACLED-Ereignisse laden")
    ap.add_argument("--days", type=int, default=None)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as s:
        AcledCollector(lookback_days=a.days).run(s)
