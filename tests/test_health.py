import os
from datetime import date, datetime, timedelta, timezone

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app import health as H

NOW = datetime(2026, 11, 5, 12, 0, tzinfo=timezone.utc)


def ago(**kw):
    return NOW - timedelta(**kw)


def test_age_status_and_humanize():
    assert H.age_status(None, NOW, 6, 24) == H.UNKNOWN
    assert H.age_status(ago(hours=1), NOW, 6, 24) == H.OK
    assert H.age_status(ago(hours=7), NOW, 6, 24) == H.WARN
    assert H.age_status(ago(hours=25), NOW, 6, 24) == H.STALE
    assert H.humanize(None, NOW) == "noch nie"
    assert H.humanize(ago(hours=5), NOW) == "vor 5 Stunden"
    assert H.humanize(ago(days=3), NOW) == "vor 3 Tagen"


def test_decide_notification_flow():
    k, st = H.decide_notification([], {}, NOW)
    assert k is None
    k, st = H.decide_notification(["hapi"], st, NOW)
    assert k == "new"
    k, st2 = H.decide_notification(["hapi"], st, NOW + timedelta(hours=2))
    assert k is None
    k, st3 = H.decide_notification(["hapi"], st2, NOW + timedelta(hours=25))
    assert k == "remind"
    k, st4 = H.decide_notification([], st3, NOW + timedelta(hours=26))
    assert k == "resolved" and st4["keys"] == []


@pytest.fixture()
def db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app import models  # noqa: F401
    from app.db import Base
    eng = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    s = sessionmaker(bind=eng)()
    yield s
    s.close()


def _ind(m, dataset, collected):
    return m.HumanitarianIndicator(conflict="SUDAN", dataset=dataset, indicator=f"x-{dataset}", admin1="", value=1,
                                   period_start=date(2026, 10, 1), source="s", collected_at=collected)


def test_report_and_notification(db, ai_on):
    from app import models as m
    db.add_all([_ind(m, "idps", ago(hours=3)), _ind(m, "casualties", ago(days=5))])
    db.commit()
    rep = H.build_report(db, NOW)
    st = {s.key: s.status for s in rep.stages}
    assert st["hapi"] == H.OK and st["casualties"] == H.STALE and st["brief"] == H.UNKNOWN
    sent = []
    fail = {"on": True}

    def sender(title, msg):
        sent.append(msg)
        return not fail["on"]

    H.run_check(db, now=NOW, sender=sender)                       # Senden scheitert -> Zustand nicht gespeichert
    assert len(sent) == 1 and "AUSFALL: Opferzahlen" in sent[0]
    fail["on"] = False
    H.run_check(db, now=NOW + timedelta(minutes=30), sender=sender)
    assert len(sent) == 2
    H.run_check(db, now=NOW + timedelta(minutes=60), sender=sender)
    assert len(sent) == 2                                          # jetzt ruhig


def test_admin_health_page(db, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker
    from app import main
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(bind=db.get_bind()))
    monkeypatch.setattr(main, "ADMIN_SECRET", "")
    r = TestClient(main.app).get("/admin/health")
    assert r.status_code == 200 and "Datenquellen" in r.text and "HDX HAPI" in r.text
