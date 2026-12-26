import os
from datetime import date, datetime, timedelta, timezone

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")
# Tests rufen /admin-Seiten ohne Anmeldung auf; im Betrieb ist /admin ohne ADMIN_SECRET/Cloudflare Access gesperrt.
os.environ.setdefault("ADMIN_ALLOW_OPEN", "1")


def seed(s):
    """Kleiner, vollstaendiger Datensatz fuer beide Konflikte (Werte frei erfunden)."""
    from app import models as m
    now = datetime.now(timezone.utc)

    def H(c, ds, ind, val, start, adm="", end=None, unit="Personen", src="Quelle X"):
        s.add(m.HumanitarianIndicator(conflict=c, dataset=ds, indicator=ind, admin1=adm, value=val, unit=unit,
                                      period_start=start, period_end=end or start, source=src, collected_at=now))
    for c in ("GAZA", "SUDAN"):
        for i, mo in enumerate((date(2026, 8, 1), date(2026, 9, 1), date(2026, 10, 1))):
            for adm, f in (("Nord", 100 + 10 * i), ("Sued", 40)):
                H(c, "conflict-events", "Todesopfer · political_violence", f, mo, adm, src="ACLED via HDX HAPI")
                H(c, "conflict-events", "Ereignisse · political_violence", f / 4, mo, adm, unit="Ereignisse")
                H(c, "conflict-events", "Todesopfer · civilian_targeting", f / 2, mo, adm)
        for p, v in zip("12345", (100, 200, 300, 150, 50)):
            H(c, "food-security", f"IPC Phase {p} (aktuell)", v, date(2026, 4, 1), end=date(2026, 7, 31), src="IPC via HDX HAPI")
        H(c, "food-security", "IPC Phase 3+ (Projektion 1)", 600, date(2026, 8, 1))
        H(c, "food-security", "IPC Phase 5 (Projektion 1)", 90, date(2026, 8, 1))
        H(c, "idps", "Binnenvertriebene · DTM", 1000, date(2026, 5, 1), src="IOM DTM via HDX HAPI")
        H(c, "idps", "Binnenvertriebene · DTM", 1200, date(2026, 9, 1), src="IOM DTM via HDX HAPI")
        H(c, "idps", "Binnenvertriebene · andere", 500, date(2026, 9, 1))
        H(c, "refugees", "Gefluechtete · Chad", 800, date(2025, 1, 1))
        H(c, "refugees", "Asylsuchende · Egypt", 300, date(2025, 1, 1))
        H(c, "humanitarian-needs", "Menschen in Not · Alle Sektoren", 5000, date(2026, 1, 1), src="OCHA HNO via HDX HAPI")
        H(c, "humanitarian-needs", "Menschen in Not · Health", 3000, date(2026, 1, 1))
        H(c, "funding", "Bedarf · HRP · X", 1e9, date(2026, 1, 1), adm="Plan", unit="USD")
        H(c, "funding", "Finanziert · HRP · X", 2.5e8, date(2026, 1, 1), adm="Plan", unit="USD")
        s.add(m.Post(source="reliefweb", source_id=c, channel_or_account="OCHA", bundesland=c, text=f"Bericht {c}",
                     url="https://reliefweb.int/x", published_at=now, content_hash=f"h{c}", is_filtered_out=False))
        s.add(m.Brief(conflict=c, week_start=date(2026, 11, 2), lang="de", text=f"Einordnung **{c}** deutsch"))
        s.add(m.Brief(conflict=c, week_start=date(2026, 11, 2), lang="en", text=f"Summary {c} english"))
    d0 = date(2026, 9, 1)
    for k in range(40):
        H("GAZA", "casualties", "killed_cum", 1000 + 10 * k, d0 + timedelta(days=k), adm="Gaza", src="MoH via TfP")
        H("GAZA", "casualties", "killed_children_cum", 300 + 3 * k, d0 + timedelta(days=k), adm="Gaza", src="MoH via TfP")
    s.commit()


@pytest.fixture()
def site(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app import models  # noqa: F401
    from app.db import Base
    import app.main
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    factory = sessionmaker(bind=eng)
    s = factory()
    seed(s)
    s.close()
    monkeypatch.setattr(app.main, "SessionLocal", factory)
    return TestClient(app.main.app), factory


@pytest.fixture
def ai_on(monkeypatch):
    """KI-Texte einschalten (Standard: aus) -- fuer Tests der Einordnung und der Ortsberichte."""
    from app import config
    monkeypatch.setenv("AI_TEXTS", "true")
    config.get_settings.cache_clear()
    yield
    config.get_settings.cache_clear()
