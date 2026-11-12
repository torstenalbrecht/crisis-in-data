"""Gemeldete Opferzahlen Gaza und Westjordanland, taeglich (Tech for Palestine, offene Daten).

  https://data.techforpalestine.org/api/v2/casualties_daily.json            Gazastreifen
  https://data.techforpalestine.org/api/v2/west_bank_daily.json             Westjordanland

Gaza: Tagesmeldungen des Gesundheitsministeriums in Gaza. Westjordanland: UN OCHA (Flash Updates,
noch nicht verifiziert, inzwischen woechentlich).
Luecken fuellt Tech for Palestine mit hochgerechneten Werten (Felder mit Praefix ext_), die wir nur
verwenden, wenn der gemeldete Wert fehlt. Kein Zugang noetig.

Gespeichert als HumanitarianIndicator: dataset "casualties", admin1 "Gaza" bzw. "Westjordanland",
indicator = Feldname (killed_cum, injured_cum ...), period_start = Meldetag.

    python -m app.collectors.casualties_collector
"""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import conflicts
from app.upsert import upsert

logger = logging.getLogger(__name__)

BASE = "https://data.techforpalestine.org/api/v2"
SOURCE_URL = "https://data.techforpalestine.org/docs/datasets/"
UPDATE_COLS = ("value", "unit", "period_end", "source", "source_url", "collected_at")
REFETCH_DAYS = 45            # spaetere Korrekturen der letzten Wochen mitnehmen

# Gebiet -> (Datei, {gespeicherter Name: [Felder in Reihenfolge der Bevorzugung]})
SERIES = {
    "Gaza": ("casualties_daily.json", {
        "killed": ["killed"],
        "killed_cum": ["killed_cum", "ext_killed_cum"],
        "injured_cum": ["injured_cum", "ext_injured_cum"],
        "killed_children_cum": ["killed_children_cum", "ext_killed_children_cum"],
        "killed_women_cum": ["killed_women_cum", "ext_killed_women_cum"],
        "press_killed_cum": ["press_killed_cum", "ext_press_killed_cum"],
        "med_killed_cum": ["med_killed_cum", "ext_med_killed_cum"],
        "civdef_killed_cum": ["civdef_killed_cum", "ext_civdef_killed_cum"],
    }),
    "Westjordanland": ("west_bank_daily.json", {
        "killed_cum": ["killed_cum", "verified.killed_cum"],
        "injured_cum": ["injured_cum", "verified.injured_cum"],
        "killed_children_cum": ["killed_children_cum", "verified.killed_children_cum"],
        "settler_attacks_cum": ["settler_attacks_cum"],
    }),
}
SOURCE = {"Gaza": "Gesundheitsministerium Gaza via Tech for Palestine",
          "Westjordanland": "UN OCHA via Tech for Palestine"}


def _get(row: dict, path: str):
    cur = row
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _num(v) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def rows_for(area: str, data: list, since: Optional[date] = None) -> list:
    fields = SERIES[area][1]
    now = datetime.now(timezone.utc)
    out = []
    for raw in data or []:
        try:
            day = date.fromisoformat(str(raw.get("report_date"))[:10])
        except (TypeError, ValueError):
            continue
        if since and day < since:
            continue
        for name, candidates in fields.items():
            value = next((v for v in (_num(_get(raw, c)) for c in candidates) if v is not None), None)
            if value is None:
                continue
            out.append({"conflict": "GAZA", "dataset": "casualties", "indicator": name, "admin1": area,
                        "value": value, "unit": "Personen" if "attacks" not in name else "Angriffe",
                        "period_start": day, "period_end": day, "source": SOURCE[area],
                        "source_url": SOURCE_URL, "collected_at": now})
    return out


class CasualtiesCollector:
    source_name = "casualties"

    def __init__(self, client: Optional[httpx.Client] = None):
        self._client = client

    def run(self, db: Session) -> int:
        from app.models import HumanitarianIndicator as H
        if "GAZA" not in conflicts.enabled_codes():
            return 0
        client = self._client or httpx.Client(timeout=60, headers={"User-Agent": "crisisindata.org"})
        total = 0
        try:
            for area, (fname, _) in SERIES.items():
                last = db.scalar(select(func.max(H.period_start)).where(
                    H.conflict == "GAZA", H.dataset == "casualties", H.admin1 == area))
                since = (last - timedelta(days=REFETCH_DAYS)) if last else None
                try:
                    resp = client.get(f"{BASE}/{fname}")
                    resp.raise_for_status()
                    rows = rows_for(area, resp.json(), since)
                    total += upsert(db, H, rows, ["conflict", "dataset", "indicator", "admin1", "period_start"],
                                    UPDATE_COLS)
                    db.commit()
                    logger.info("Opferzahlen %s: %d Werte%s", area, len(rows), f" ab {since}" if since else "")
                except Exception:
                    db.rollback()
                    logger.exception("Opferzahlen %s fehlgeschlagen", area)
        finally:
            if self._client is None:
                client.close()
        return total


if __name__ == "__main__":
    from app.db import SessionLocal
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as s:
        CasualtiesCollector().run(s)
