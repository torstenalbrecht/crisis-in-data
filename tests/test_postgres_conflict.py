"""Konfliktmonitor gegen ECHTES PostgreSQL (uebersprungen ohne TEST_PG_URL): Upserts und Kartenabfrage.

Legt die eigenen Tabellen an und leert sie -> NUR gegen eine Testdatenbank verwenden!
"""
import os
from datetime import date, datetime, timedelta, timezone

import pytest

PG = os.environ.get("TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG, reason="TEST_PG_URL nicht gesetzt")
os.environ.setdefault("DATABASE_URL", "sqlite://")


@pytest.fixture()
def db():
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from app import models as m
    eng = create_engine(PG)
    m.Base.metadata.create_all(eng, tables=[m.ConflictEvent.__table__, m.HumanitarianIndicator.__table__])
    with eng.begin() as c:
        c.execute(text("TRUNCATE conflict_events, humanitarian_indicators"))
    s = sessionmaker(bind=eng)()
    yield s
    s.close()


def test_acled_upsert_on_postgres(db):
    from app.collectors.acled_collector import AcledCollector
    from app.models import ConflictEvent
    today = datetime.now(timezone.utc).date()
    raw = {"event_id_cnty": "PSE1", "event_date": (today - timedelta(days=1)).isoformat(), "event_type": "Battles",
           "country": "Palestine", "admin1": "Gaza Strip", "latitude": "31.5", "longitude": "34.45",
           "fatalities": "3", "civilian_targeting": ""}
    col = AcledCollector(lookback_days=1, settings=object())
    assert col.store(db, [raw, dict(raw, fatalities="5")]) == 1        # Dublette im selben Abruf
    col.store(db, [dict(raw, fatalities="7")])
    db.expire_all()
    ev = db.get(ConflictEvent, "PSE1")
    assert ev.fatalities == 7 and ev.conflict == "GAZA"

    from app import lage_data
    pts = lage_data.event_points(db, "GAZA")
    assert pts[0]["fatalities"] == 7 and pts[0]["admin1"] == "Gaza Strip"


def test_hapi_upsert_on_postgres(db):
    from app.collectors.hapi_collector import HapiCollector, map_food_security
    from app.models import HumanitarianIndicator
    from app.upsert import upsert
    from app.collectors.hapi_collector import UPDATE_COLS
    row = map_food_security({"ipc_phase": "4", "ipc_type": "current", "population_in_phase": 10,
                             "reference_period_start": "2026-05-01"}, "SUDAN")
    keys = ["conflict", "dataset", "indicator", "admin1", "period_start"]
    upsert(db, HumanitarianIndicator, [row], keys, UPDATE_COLS)
    upsert(db, HumanitarianIndicator, [dict(row, value=20)], keys, UPDATE_COLS)
    db.commit()
    rows = db.query(HumanitarianIndicator).all()
    assert len(rows) == 1 and rows[0].value == 20 and rows[0].period_start == date(2026, 5, 1)
    assert HapiCollector  # Import-Check
