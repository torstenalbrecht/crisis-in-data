"""Daten fuer die Karte.

- district_map: ACLED-Zahlen je Kreis aus HDX HAPI (kein ACLED-Konto noetig), Standard.
- event_points: ACLED-Einzelereignisse, nur wenn ein ACLED-API-Zugang besteht.
ACLED-Bedingungen: Ereignisse werden nur aggregiert gezeigt (Zahlen je Ort), keine Einzelereignis-Texte.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session


def _today() -> date:
    return datetime.now(timezone.utc).date()


def event_points(db: Session, code: str, days: int = 30, today: Optional[date] = None) -> list:
    """Ereignisse je Ort (gerundete Koordinaten) fuer die Karte -- nur Zaehlungen, keine Einzeltexte."""
    from app.models import ConflictEvent as E
    today = today or _today()
    rows = db.execute(select(E.location, E.admin1, E.latitude, E.longitude, E.fatalities, E.civilian_targeting)
                      .where(E.conflict == code, E.event_date > today - timedelta(days=days), E.event_date <= today,
                             E.latitude.is_not(None), E.longitude.is_not(None))).all()
    pts: dict = {}
    for loc, adm, lat, lon, fat, civ in rows:
        key = (round(lat, 2), round(lon, 2))
        p = pts.setdefault(key, {"lat": key[0], "lon": key[1], "location": loc or adm or "", "admin1": adm or "",
                                 "events": 0, "fatalities": 0, "civilian": 0})
        p["events"] += 1
        p["fatalities"] += int(fat or 0)
        p["civilian"] += 1 if civ else 0
    return sorted(pts.values(), key=lambda p: (-p["fatalities"], -p["events"]))


MAP_MONTHS = 3


def district_map(db: Session, code: str, months: int = MAP_MONTHS) -> dict:
    """ACLED-Ereignisse und Todesopfer je Kreis der letzten `months` Monate (HDX HAPI), mit Kartenpunkten."""
    from app import admin_points, conflicts
    from app.collectors.hapi_collector import ADM2_DATASET
    from app.models import HumanitarianIndicator as H
    c = conflicts.get(code)
    rows = db.execute(select(H.admin1, H.indicator, H.value, H.period_start)
                      .where(H.conflict == c.code, H.dataset == ADM2_DATASET, H.period_start.is_not(None))).all()
    if not rows:
        return {"points": [], "missing": [], "since": None, "until": None}
    until = max(r.period_start for r in rows)
    y, m = until.year, until.month - (months - 1)
    while m < 1:
        y, m = y - 1, m + 12
    since = date(y, m, 1)
    agg: dict = {}
    for key, ind, val, start in rows:
        if start < since:
            continue
        a = agg.setdefault(key, [0, 0, 0, 0])
        i = {"Ereignisse · political_violence": 0, "Todesopfer · political_violence": 1,
             "Ereignisse · civilian_targeting": 2, "Todesopfer · civilian_targeting": 3}.get(ind)
        if i is not None:
            a[i] += val or 0
    items = []
    for key, (ev, fat, cev, cfat) in agg.items():
        adm1, _, adm2 = key.partition("|")
        items.append((adm1, adm2, ev, fat, cev, cfat))
    pts, missing = admin_points.district_points(c.iso3, items)
    return {"points": pts, "missing": missing, "since": since, "until": until,
            "attribution": admin_points.attribution(c.iso3)}
