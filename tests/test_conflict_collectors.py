"""Collectors for the conflict monitor: ReliefWeb, ACLED, HDX HAPI, DIP -- without network (httpx.MockTransport)."""
import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

import httpx
import pytest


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


def _settings(**kw):
    base = dict(
        reliefweb_appname="konfliktmonitor-test", reliefweb_lookback_days=2, reliefweb_max_reports=200,
        acled_email="me@example.org", acled_password="pw", acled_lookback_days=7, acled_max_pages=3,
        hapi_app_identifier="abc", hapi_base_url="https://hapi.example/api/v2",
        hapi_dataset_list=["food-security", "idps", "humanitarian-needs", "refugees"],
        dip_api_key="k", dip_lookback_days=2, dip_max_pages=3,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


# ── ReliefWeb ────────────────────────────────────────────────────────────────

def test_reliefweb_queries_each_conflict_and_parses_reports():
    from app.collectors.reliefweb_collector import ReliefWebCollector
    seen = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        iso = body["filter"]["conditions"][0]["value"]
        seen.append((req.url.params["appname"], iso))
        return httpx.Response(200, json={"data": [{
            "id": f"{iso}-1",
            "fields": {"title": f"Flash Update {iso}", "url_alias": f"https://reliefweb.int/report/{iso}",
                       "date": {"created": "2026-10-27T10:00:00+00:00", "original": "2026-10-27T08:00:00+00:00"},
                       "source": [{"shortname": "OCHA", "name": "UN OCHA"}], "format": [{"name": "Situation Report"}],
                       "body": "Body text"}},
            {"id": "x", "fields": {"title": ""}},          # no title -> discarded
        ]})

    items = ReliefWebCollector(client=_client(handler), settings=_settings()).collect()
    assert seen == [("konfliktmonitor-test", c.lower()) for c in ("PSE", "SDN", "COD", "MMR", "YEM", "UKR")]
    assert [i.bundesland for i in items] == ["GAZA", "SUDAN", "COD", "MMR", "YEM", "UKR"]
    it = items[1]
    assert it.source == "reliefweb" and it.channel_or_account == "ReliefWeb: OCHA"
    assert it.text.startswith("Flash Update sdn [Situation Report]\n\nBody text")
    assert it.published_at == datetime(2026, 10, 27, 8, tzinfo=timezone.utc)
    assert it.url == "https://reliefweb.int/report/sdn"


def test_reliefweb_without_appname_does_nothing():
    from app.collectors.reliefweb_collector import ReliefWebCollector

    def handler(req):  # pragma: no cover - must not be called
        raise AssertionError("no request without an appname")
    assert ReliefWebCollector(client=_client(handler), settings=_settings(reliefweb_appname="")).collect() == []


# ── ACLED ────────────────────────────────────────────────────────────────────

ACLED_ROW = {
    "event_id_cnty": "SDN12345", "event_date": "2026-10-25", "disorder_type": "Political violence",
    "event_type": "Violence against civilians", "sub_event_type": "Attack", "actor1": "Rapid Support Forces",
    "actor2": "Civilians (Sudan)", "civilian_targeting": "Civilian targeting", "country": "Sudan",
    "admin1": "North Darfur", "admin2": "El Fasher", "location": "El Fasher", "latitude": "13.6279",
    "longitude": "25.3494", "geo_precision": "1", "fatalities": "14", "notes": "...", "source": "Radio Dabanga",
    "timestamp": "1761400000",
}


def test_acled_auth_fetch_and_upsert(db):
    from app.collectors.acled_collector import AcledCollector
    from app.models import ConflictEvent
    calls = []

    def handler(req: httpx.Request):
        if req.url.path == "/oauth/token":
            form = dict(x.split("=") for x in req.content.decode().split("&"))
            assert form["grant_type"] == "password" and form["client_id"] == "acled"
            return httpx.Response(200, json={"access_token": "TOKEN", "expires_in": 86400})
        assert req.headers["Authorization"] == "Bearer TOKEN"
        calls.append(dict(req.url.params))
        rows = [ACLED_ROW] if req.url.params["country"] == "Sudan" else []
        return httpx.Response(200, json={"status": 200, "success": True, "count": len(rows), "data": rows})

    col = AcledCollector(client=_client(handler), settings=_settings())
    raws = col.fetch(today=date(2026, 10, 28))
    assert [c["country"] for c in calls] == ["Palestine", "Sudan", "Democratic Republic of Congo", "Myanmar", "Yemen", "Ukraine"]
    assert calls[0]["event_date"] == "2026-10-21|2026-10-28" and calls[0]["event_date_where"] == "BETWEEN"
    assert col.store(db, raws) == 1
    ev = db.get(ConflictEvent, "SDN12345")
    assert ev.conflict == "SUDAN" and ev.fatalities == 14 and ev.civilian_targeting is True
    assert ev.latitude == pytest.approx(13.6279) and ev.event_date == date(2026, 10, 25)

    # ACLED corrects later: same ID -> update instead of duplicate
    col.store(db, [dict(ACLED_ROW, fatalities="20")])
    db.expire_all()
    assert db.query(ConflictEvent).count() == 1 and db.get(ConflictEvent, "SDN12345").fatalities == 20


def test_acled_rejects_unknown_country_and_missing_credentials():
    from app.collectors.acled_collector import AcledCollector
    assert AcledCollector.to_row(dict(ACLED_ROW, country="Germany")) is None
    assert AcledCollector.to_row(dict(ACLED_ROW, event_date="kaputt")) is None
    assert AcledCollector(settings=_settings(acled_password="")).fetch() == []


def test_acled_login_error_is_raised():
    from app.collectors.acled_collector import AcledCollector, AcledError
    col = AcledCollector(client=_client(lambda r: httpx.Response(401, json={})), settings=_settings())
    with pytest.raises(AcledError):
        col.fetch()


# ── HDX HAPI ─────────────────────────────────────────────────────────────────

def test_hapi_maps_datasets_skips_admin2_and_upserts(db):
    from app.collectors.hapi_collector import HapiCollector
    from app.models import HumanitarianIndicator
    paths = []

    def handler(req: httpx.Request):
        p = req.url.path
        paths.append((p, dict(req.url.params)))
        country = req.url.params.get("location_code") or req.url.params.get("origin_location_code")
        if country != "SDN":
            return httpx.Response(200, json={"data": []})
        if p.endswith("/food-security"):
            data = [
                {"ipc_phase": "5", "ipc_type": "current", "population_in_phase": 637000, "admin1_name": "North Darfur",
                 "reference_period_start": "2026-06-01T00:00:00", "reference_period_end": "2026-09-30T00:00:00"},
                {"ipc_phase": "5", "ipc_type": "current", "population_in_phase": 1000, "admin1_name": "North Darfur",
                 "admin2_name": "El Fasher", "reference_period_start": "2026-06-01"},          # district level -> dropped
            ]
        elif p.endswith("/idps"):
            data = [{"population": 9000000, "assessment_type": "BA", "operation": "Sudan Crisis",
                     "reporting_round": 22, "reference_period_start": "2026-09-01"}]
        elif p.endswith("/humanitarian-needs"):
            data = [{"population_status": "INN", "sector_name": "Health", "category": "total",
                     "population": 20300000, "reference_period_start": "2026-01-01"},
                    {"population_status": "INN", "sector_name": "Health", "category": "Children - Female",
                     "population": 5, "reference_period_start": "2026-01-01"}]                 # subgroup -> dropped
        else:
            assert req.url.params["origin_location_code"] == "SDN"
            data = [{"population_group": "REF", "asylum_location_name": "Chad", "gender": "all", "age_range": "ALL",
                     "population": 850000, "reference_period_start": "2026-01-01"}]
        return httpx.Response(200, json={"data": data})

    n = HapiCollector(client=_client(handler), settings=_settings()).run(db)
    assert n == 4
    rows = {(r.dataset, r.indicator, r.admin1): r.value for r in db.query(HumanitarianIndicator)}
    assert rows == {
        ("food-security", "IPC Phase 5 (current)", "North Darfur"): 637000,
        ("idps", "IDPs · BA · Sudan Crisis · 22", ""): 9000000,
        ("humanitarian-needs", "In need · Health", ""): 20300000,
        ("refugees", "Refugees · Chad", ""): 850000,
    }
    assert all(params["app_identifier"] == "abc" for _, params in paths)
    # second run: no duplicates
    HapiCollector(client=_client(handler), settings=_settings()).run(db)
    assert db.query(HumanitarianIndicator).count() == 4


def test_hapi_without_identifier_does_nothing(db):
    from app.collectors.hapi_collector import HapiCollector
    assert HapiCollector(settings=_settings(hapi_app_identifier="")).run(db) == 0


# ── DIP (Bundestag) ───────────────────────────────────────────────────────────

def test_dip_keeps_only_conflict_related_activities_and_pages():
    from app.collectors.dip_collector import DIPCollector
    pages = {
        None: {"cursor": "c2", "documents": [
            {"id": 1, "titel": "Humanitäre Lage im Gazastreifen", "aktivitaetsart": "Rede",
             "fundstelle": {"datum": "2026-10-27", "pdf_url": "https://dip/1.pdf"}},
            {"id": 2, "titel": "Rentenanpassung 2027", "aktivitaetsart": "Antrag", "fundstelle": {"datum": "2026-10-27"}},
        ]},
        "c2": {"cursor": "c3", "documents": [
            {"id": 3, "titel": "Kleine Anfrage zur Lage in Afrika", "aktivitaetsart": "Kleine Anfrage",
             "deskriptor": [{"name": "Sudan"}, {"name": "Humanitäre Hilfe"}], "fundstelle": {"datum": "2026-10-26"}},
        ]},
        "c3": {"cursor": "c3", "documents": []},
    }

    def handler(req):
        return httpx.Response(200, json=pages[req.url.params.get("cursor")])

    items = DIPCollector(client=_client(handler), settings=_settings()).collect()
    assert [(i.source_id, i.bundesland) for i in items] == [("1", "GAZA"), ("3", "SUDAN")]
    assert "Schlagworte: Sudan" in items[1].text


def test_migration_0023_renames_german_labels(tmp_path):
    """Rows stored by the old collectors get the English names; downgrade restores the German ones."""
    import importlib.util
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, text

    spec = importlib.util.spec_from_file_location(
        "m0023", Path(__file__).parent.parent / "migrations/versions/0023_english_data_labels.py")
    mig = importlib.util.module_from_spec(spec)
    eng = create_engine(f"sqlite:///{tmp_path}/m.db")
    old = [("conflict-events", "Todesopfer · political_violence", "", "Personen", "ACLED via HDX HAPI"),
           ("conflict-events-adm2", "Ereignisse · civilian_targeting", "A|B", "Ereignisse", "ACLED via HDX HAPI"),
           ("food-security", "IPC Phase 3+ (Projektion 1)", "", "Personen", "IPC"),
           ("food-security", "Bevoelkerung analysiert (aktuell)", "", "Personen", "IPC"),
           ("idps", "Binnenvertriebene · DTM · 3", "", "Personen", "IOM"),
           ("humanitarian-needs", "Menschen in Not · Alle Sektoren", "", "Personen", "OCHA"),
           ("refugees", "Binnenvertriebene (UNHCR) · Chad", "", "Personen", "UNHCR"),
           ("refugees", "Gefluechtete · Chad", "", "Personen", "UNHCR"),
           ("funding", "Bedarf · Aufruf", "", "USD", "FTS"),
           ("casualties", "killed_cum", "Westjordanland", "Personen", "UN OCHA via Tech for Palestine"),
           ("casualties", "killed_cum", "Gaza", "Personen", "Gesundheitsministerium Gaza via Tech for Palestine"),
           ("sea-ice", "Arktisches Meereis im September", "", "Mio. km²", "NSIDC"),
           ("temperature-era5", "ERA5 Temperaturabweichung gegenueber 1991-2020 (Tag)", "", "°C", "C3S")]
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE humanitarian_indicators (id INTEGER PRIMARY KEY, dataset TEXT, indicator TEXT, "
                          "admin1 TEXT, unit VARCHAR(32) NOT NULL DEFAULT 'Personen', source TEXT)"))
        for row in old:
            conn.execute(text("INSERT INTO humanitarian_indicators (dataset, indicator, admin1, unit, source) "
                              "VALUES (:d, :i, :a, :u, :s)"), dict(zip("diaus", row)))
        spec.loader.exec_module(mig)
        mig.op = Operations(MigrationContext.configure(conn))
        mig.upgrade()
        new = conn.execute(text("SELECT dataset, indicator, admin1, unit, source FROM humanitarian_indicators "
                                "ORDER BY id")).all()
        assert [tuple(r) for r in new] == [
            ("conflict-events", "Fatalities · political_violence", "", "people", "ACLED via HDX HAPI"),
            ("conflict-events-adm2", "Events · civilian_targeting", "A|B", "events", "ACLED via HDX HAPI"),
            ("food-security", "IPC Phase 3+ (first projection)", "", "people", "IPC"),
            ("food-security", "Population analysed (current)", "", "people", "IPC"),
            ("idps", "IDPs · DTM · 3", "", "people", "IOM"),
            ("humanitarian-needs", "In need · All sectors", "", "people", "OCHA"),
            ("refugees", "IDPs (UNHCR) · Chad", "", "people", "UNHCR"),
            ("refugees", "Refugees · Chad", "", "people", "UNHCR"),
            ("funding", "Requirements · Appeal", "", "USD", "FTS"),
            ("casualties", "killed_cum", "West Bank", "people", "UN OCHA via Tech for Palestine"),
            ("casualties", "killed_cum", "Gaza", "people", "Ministry of Health Gaza via Tech for Palestine"),
            ("sea-ice", "Arctic sea ice extent in September", "", "million km²", "NSIDC"),
            ("temperature-era5", "ERA5 temperature anomaly vs 1991-2020 (day)", "", "°C", "C3S")]
        mig.op = Operations(MigrationContext.configure(conn))
        mig.downgrade()
        back = conn.execute(text("SELECT dataset, indicator, admin1, unit, source FROM humanitarian_indicators "
                                 "ORDER BY id")).all()
        assert [tuple(r) for r in back] == old
