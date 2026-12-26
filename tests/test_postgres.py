"""Integrationstest gegen ein ECHTES PostgreSQL (uebersprungen, wenn TEST_PG_URL fehlt).

  TEST_PG_URL=postgresql+psycopg2://postgres@localhost:5432/cidtest pytest tests/test_postgres.py

Prueft, was SQLite nicht kann: Upserts und Abfragen der Datenseite auf PostgreSQL.
Legt die Tabellen selbst an und loescht sie danach wieder -> NUR gegen eine Testdatenbank verwenden!
"""
import os
from datetime import datetime, timezone

import pytest

PG = os.environ.get("TEST_PG_URL")
pytestmark = pytest.mark.skipif(not PG, reason="TEST_PG_URL nicht gesetzt")
os.environ.setdefault("DATABASE_URL", "sqlite://")

@pytest.fixture()
def db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app import models  # noqa: F401
    from app.db import Base
    eng = create_engine(PG)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    s = sessionmaker(bind=eng)()
    yield s
    s.close()
    Base.metadata.drop_all(eng)


def test_stats_upsert(db):
    from app import stats as S
    from app.models import PageviewDaily as P
    c = S.Collector(secret="s")
    now = datetime.now(timezone.utc)
    for ip in ("1.1.1.1", "2.2.2.2"):
        c.record("/a", "web", ip=ip, ua="Firefox", now=now)
    assert c.flush(db) > 0
    c.record("/a", "web", ip="3.3.3.3", ua="Firefox", now=now)
    assert c.flush(db) > 0
    r = db.query(P).filter(P.path == "/a").one()
    assert (r.views, r.visitors) == (3, 3)        # Aufrufe addiert; Tages-Hashes bleiben im RAM -> 3 verschiedene Besucher


def test_health_state_and_sitemap(db):
    from app import health, models as m
    from app.seo import collect_entries
    from datetime import date
    db.add(m.HumanitarianIndicator(conflict="SUDAN", dataset="idps", indicator="x", admin1="", value=1,
                                   period_start=date(2026, 9, 1), source="s", collected_at=datetime.now(timezone.utc)))
    db.commit()
    st = {s.key: s for s in health.build_report(db).stages}
    assert st["hapi"].status == health.OK and st["dip"].status == health.UNKNOWN
    health.run_check(db, notify=False)
    assert db.get(m.AppState, health.STATE_KEY) is not None
    paths = {e.path for e in collect_entries(db)}
    assert "/lage/gaza" in paths and not any(p.startswith("/en") for p in paths)   # nur Englisch, ohne Praefix


def test_persist_items_dedupe_on_pg(db):
    from app.collectors.base import RawItem
    from app.models import Post
    from app.pipeline.dedupe import persist_items
    now = datetime.now(timezone.utc)
    items = [RawItem("reliefweb", "1", "OCHA", None, "Gaza Strip: Humanitarian Update", "https://r/1", now, bundesland="GAZA"),
             RawItem("reliefweb", "2", "OCHA", None, "Unrelated report", "https://r/2", now)]
    assert persist_items(db, items) == 2
    assert persist_items(db, items) == 0
    rows = {p.source_id: p for p in db.query(Post)}
    assert rows["1"].bundesland == "GAZA" and not rows["1"].is_filtered_out and rows["2"].is_filtered_out


def test_site_queries_and_brief_upsert_on_pg(db):
    from datetime import date
    from conftest import seed
    from app import data
    from app.models import Brief
    from app.upsert import upsert
    seed(db)
    assert data.violence_monthly(db, "SUDAN")[-1]["fatalities"] == 160
    assert data.casualties(db, "Gaza")["latest"]["killed_cum"] == 1390
    row = {"conflict": "GAZA", "week_start": date(2026, 11, 2), "lang": "de", "text": "neu", "model": "m", "facts": "{}",
           "created_at": datetime.now(timezone.utc)}
    upsert(db, Brief, [row], ["conflict", "week_start", "lang"], ("text", "model", "facts", "created_at"))
    db.commit()
    assert db.query(Brief).filter_by(conflict="GAZA", lang="de").one().text == "neu"
