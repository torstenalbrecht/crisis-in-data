import os
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")

from app.seo import Entry, build_sitemap

NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}


def parse(xml):
    root = ET.fromstring(xml.encode("utf-8"))   # wirft bei kaputtem XML
    return {u.find("s:loc", NS).text: (u.find("s:lastmod", NS).text if u.find("s:lastmod", NS) is not None else None)
            for u in root.findall("s:url", NS)}


def test_build_valid_xml_dedupe_escape():
    xml = build_sitemap([Entry("/", date(2026, 9, 30)), Entry("/", date(2020, 1, 1)),
                         Entry("/persons/a&b"), Entry("/x", None)], site="https://example.org")
    got = parse(xml)
    assert got == {"https://example.org/": "2026-09-30", "https://example.org/persons/a&b": None,
                   "https://example.org/x": None}
    assert "&amp;" in xml and xml.startswith('<?xml version="1.0" encoding="UTF-8"?>')


@pytest.fixture()
def db():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db import Base
    from app import models as m
    eng = create_engine("sqlite://")
    Base.metadata.create_all(eng, tables=[m.HumanitarianIndicator.__table__])
    s = sessionmaker(bind=eng)()
    yield s
    s.close()


def test_collect_entries(db):
    from app import models as m
    from app.seo import collect_entries
    d = datetime(2026, 9, 29, 12, tzinfo=timezone.utc)
    db.add(m.HumanitarianIndicator(conflict="SUDAN", dataset="idps", indicator="x", admin1="", value=1,
                                   period_start=date(2026, 8, 1), source="s", collected_at=d))
    db.commit()
    got = {e.path: e.lastmod for e in collect_entries(db)}
    assert got["/"] == date(2026, 9, 29) and got["/lage/sudan"] == date(2026, 9, 29)
    assert not any(p.startswith("/en") for p in got)           # nur noch eine Sprache
    assert got["/methodik"] is None                        # keine erfundenen lastmod-Werte
    assert not any(p.startswith(("/summaries", "/narrative", "/lagebilder")) for p in got)
    parse(build_sitemap(list(collect_entries(db))))        # Ergebnis ist valides XML


def test_empty_db(db):
    from app.seo import collect_entries
    got = {e.path for e in collect_entries(db)}
    assert {"/", "/lage/gaza", "/impressum", "/bildzeuge", "/custody"} <= got
