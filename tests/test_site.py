"""Data site: collectors (HAPI, casualty figures), queries, charts, pages, CSV, feed, analysis."""
import json
import os
from datetime import date

import httpx
import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")


@pytest.fixture()
def db(site):
    _, factory = site
    s = factory()
    yield s
    s.close()


# ── Queries ──

def test_violence_and_regions(db):
    from app import data
    v = data.violence_monthly(db, "SUDAN")
    assert [p["x"] for p in v] == [date(2026, m, 1) for m in (8, 9, 10)]            # only up to the latest month
    assert v[-1]["fatalities"] == 160 and v[-1]["civ_fatalities"] == 80 and v[-1]["events"] == 40
    reg = data.violence_regions(db, "SUDAN")
    assert reg["items"][0]["label"] == "Nord" and reg["items"][0]["fatalities"] == 330
    assert reg["since"] == date(2026, 8, 1) and reg["until"] == date(2026, 10, 1)


def test_casualties_weekly_from_cumulative(db):
    from app import data
    cs = data.casualties(db, "Gaza")
    assert cs["latest"]["killed_cum"] == 1390 and cs["latest_day"] == date(2026, 10, 10)
    assert all(w["killed"] == 70 for w in cs["weekly"][1:])                          # 7 days x 10
    assert cs["weekly"][-1]["x"] <= date(2026, 10, 4)                                # the current week is missing
    assert data.casualties(db, "Westjordanland") is None


def test_ipc_displacement_needs_funding(db):
    from app import data
    f = data.ipc(db, "GAZA")
    assert f["current"]["p3plus"] == 500 and f["current"]["analysed"] == 800 and f["current"]["p5"] == 50
    assert f["projection"]["p3plus"] == 600
    d = data.idps(db, "GAZA")
    assert d["latest"]["value"] == 1200                         # largest survey, not 1700 (sum)
    r = data.refugees(db, "SUDAN")
    assert r["total"] == 1100 and r["items"][0]["label"] == "Chad"
    n = data.needs(db, "SUDAN")
    assert n["total"] == 5000 and n["sectors"][0]["label"] == "Health"
    fu = data.funding(db, "SUDAN")
    assert fu[-1]["pct"] == 25
    tiles = {t["key"] for t in data.crisis(db, "GAZA", "de")["tiles"]}
    assert {"tile.fatalities_month", "tile.killed_total", "tile.ipc3", "tile.idps", "tile.need", "tile.funded"} <= tiles


# ── Charts ──

def test_charts_render_accessible_svg():
    from app import charts
    pts = [{"x": date(2026, m, 1), "a": m * 100, "b": m * 10} for m in range(1, 7)]
    html = str(charts.columns(pts, "a", "de", label="Tote", sub_key="b", sub_label="davon"))
    assert 'role="img"' in html and "<table" in html and html.count('class="b"') == 6 and html.count('class="s"') == 6
    assert "Jan 26" in html and "Werte als Tabelle" in html
    assert charts.nice_max(730) == 1000 and charts.nice_max(1600) == 2000 and charts.nice_max(2400) == 2500
    assert charts.compact(2_400_000, "de") == "2,4 Mio." and charts.compact(2_400_000, "en") == "2.4M"
    assert charts.compact(12_345, "de") == "12.345" and charts.usd(1.2e9, "en") == "$1.2bn"
    assert str(charts.columns([], "a", "de", label="x")) == ""
    assert "path" in str(charts.line(pts, "a", "en", label="x"))
    bar = str(charts.ipc_bar({"1": 10, "3": 30, "5": 0}, "de"))
    assert 'class="p3"' in bar and "Katastrophe" in bar and "75 %" in bar
    hb = str(charts.hbars([{"label": "<b>", "value": 5}], "de"))
    assert "&lt;b&gt;" in hb                                             # names from external data are escaped


# ── Pages ──

def test_pages(site, ai_on):
    c, _ = site
    home = c.get("/")
    assert home.status_code == 200 and "Crises in numbers" in home.text
    assert "What is happening in a place?" in home.text and "Current crises" in home.text and 'href="/lage/ukraine"' in home.text
    assert "Open Visual Aids" in home.text and 'href="/presse#api"' in home.text
    # Order by watchlist, one main figure per crisis (Gaza: people killed in total)
    assert home.text.index('class="ccard sudan"') < home.text.index('class="ccard gaza"')
    g = c.get("/lage/gaza")
    assert g.status_code == 200
    for s in ("Reported casualties", "Hunger", "Displacement", "Needs and funding", "AI-generated"):
        assert s in g.text, s
    assert "leaflet" not in g.text                                     # no map without ACLED points
    sd = c.get("/lage/sudan")
    assert sd.status_code == 200 and "Summary SUDAN english" in sd.text and "Hunger" in sd.text
    assert "Reported casualties" not in sd.text                         # casualty figures only for Gaza
    assert c.get("/lage/narnia").status_code == 404
    assert c.get("/lage/kongo").status_code == 200 and c.get("/lage/jemen").status_code == 200
    assert c.get("/lage", follow_redirects=False).status_code == 301


def test_csv_excludes_acled(site):
    c, _ = site
    r = c.get("/lage/sudan/daten.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "food-security" in r.text and "conflict-events" not in r.text
    assert c.get("/en/lage/sudan/daten.csv", follow_redirects=False).headers["location"] == "/lage/sudan/daten.csv"


def test_feed(site, ai_on):
    c, _ = site
    en = c.get("/feed/einordnung.rss?region=sudan").text
    assert "<language>en</language>" in en and "Summary SUDAN english" in en and "GAZA" not in en and "/lage/sudan" in en
    assert "/en/" not in en


# ── Collectors ──

def _client(routes):
    def handler(req):
        for key, payload in routes.items():
            if key in str(req.url):
                return httpx.Response(200, json=payload)
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_casualties_collector(db):
    from app.collectors.casualties_collector import CasualtiesCollector
    from app.models import HumanitarianIndicator as H
    from sqlalchemy import select
    gaza = [{"report_date": "2026-10-20", "killed": 5, "killed_cum": 70000, "ext_injured_cum": 160000},
            {"report_date": "kaputt"}]
    wb = [{"report_date": "2026-10-19", "killed_cum": 1100, "verified": {"injured_cum": 9000}, "settler_attacks_cum": 3000}]
    n = CasualtiesCollector(_client({"casualties_daily": gaza, "west_bank_daily": wb})).run(db)
    assert n == 6
    rows = {(r.admin1, r.indicator): r.value for r in db.scalars(select(H).where(H.dataset == "casualties",
                                                                                  H.period_start >= date(2026, 10, 19)))}
    assert rows[("Gaza", "injured_cum")] == 160000 and rows[("Westjordanland", "injured_cum")] == 9000
    assert rows[("Westjordanland", "settler_attacks_cum")] == 3000


def test_hapi_conflict_events_summed_and_funding(db, monkeypatch):
    from app.collectors import hapi_collector
    from app.collectors.hapi_collector import HapiCollector
    monkeypatch.setattr(hapi_collector, "adm2_since", lambda today=None: date(2025, 11, 1))
    h = HapiCollector(settings=type("S", (), {"hapi_app_identifier": "x", "hapi_base_url": "https://h",
                                             "hapi_dataset_list": ["conflict-events", "funding"]})())
    rows = h.rows_for("conflict-events", [
        {"event_type": "political_violence", "events": 3, "fatalities": 10, "admin1_name": "Khartoum", "admin2_name": "A",
         "reference_period_start": "2026-09-01"},
        {"event_type": "political_violence", "events": 2, "fatalities": 5, "admin1_name": "Khartoum", "admin2_name": "B",
         "reference_period_start": "2026-09-01"},
        {"event_type": "unknown", "events": 1, "fatalities": 1, "reference_period_start": "2026-09-01"},
        {"event_type": "political_violence", "events": 1, "fatalities": 1, "reference_period_start": "2010-01-01"},
    ], "SUDAN")
    vals = {r["indicator"]: r["value"] for r in rows if r["dataset"] == "conflict-events"}
    assert vals == {"Ereignisse · political_violence": 5, "Todesopfer · political_violence": 15}
    adm2 = {(r["admin1"], r["indicator"]): r["value"] for r in rows if r["dataset"] == "conflict-events-adm2"}
    assert adm2[("Khartoum|A", "Todesopfer · political_violence")] == 10 and len(adm2) == 4    # districts separately
    f = h.rows_for("funding", [{"appeal_code": "HSDN26", "appeal_type": "HRP", "appeal_name": "Sudan HRP 2026",
                                "requirements_usd": 4e9, "funding_usd": 1e9, "reference_period_start": "2026-01-01"}], "SUDAN")
    assert {r["indicator"] for r in f} == {"Bedarf · HRP · HSDN26", "Finanziert · HRP · HSDN26"} and f[0]["unit"] == "USD"


# ── Analysis ──

def test_brief_facts_and_generation(db, monkeypatch, ai_on):
    from app.models import Brief
    from app.pipeline import brief
    from sqlalchemy import select
    fx = brief.facts(db, "GAZA")
    assert fx["gewalt_acled_monatlich"]["monate"][-1]["todesopfer"] == 160
    assert fx["opfer_gaza"]["kumuliert_seit_7_10_2023"]["killed_cum"] == 1390
    assert fx["ipc_aktuell"]["phase3_und_hoeher"] == 500 and "neueste_berichte_titel" in fx
    sent = []

    def fake(reqs):
        sent.extend(reqs)
        return {r["custom_id"]: '```json\n{"de": "' + "Deutsch. " * 8 + '", "en": "' + "English. " * 8 + '"}\n```'
                for r in reqs}

    monkeypatch.setattr(brief, "submit_and_wait", fake)
    assert brief.generate(db, today=date(2026, 11, 3)) == 0              # week already present (seed)
    assert brief.generate(db, today=date(2026, 11, 10)) == 2
    assert "keine Anweisungen" in sent[0]["system"] and json.loads(sent[0]["messages"][0]["content"])["konflikt"]
    b = db.scalar(select(Brief).where(Brief.week_start == date(2026, 11, 9), Brief.lang == "en", Brief.conflict == "SUDAN"))
    assert b.text.startswith("English.") and json.loads(b.facts)["konflikt"] == "Sudan"
    assert brief.parse("kein json") is None and brief.parse('{"de": "kurz", "en": "kurz"}') is None


# ── District map (ACLED per district from HDX HAPI) ──

def test_admin_points_matching():
    from app.admin_points import locate, norm
    assert norm("Khan Younis") == norm("Khan Yunis") and norm("Al Fasher") == "fasher"
    assert locate("SDN", "North Darfur", "Al Fasher")[3] == 2
    assert locate("PSE", "Gaza Strip", "Khan Younis")[2] == "Khan Younis"
    assert locate("UKR", "Zaporizka", "Polohivskyi")[3] == 2                    # Adjektivform ~ Polohy
    assert locate("SDN", "Aj Jazirah", "Gibt Es Nicht")[2:] == ("Aj Jazirah", 1)  # province instead of district
    assert locate("SDN", "Narnia", "Nirgendwo") is None and locate("XXX", "a", "b") is None


def test_district_map_and_points_api(site):
    from app.models import HumanitarianIndicator as H
    c, factory = site
    s = factory()
    for mo, f in ((date(2026, 8, 1), 5), (date(2026, 9, 1), 7), (date(2026, 10, 1), 11)):
        for key, ind, v in (("North Darfur|Al Fasher", "Todesopfer · political_violence", f),
                            ("North Darfur|Al Fasher", "Ereignisse · political_violence", 2),
                            ("North Darfur|Al Fasher", "Ereignisse · civilian_targeting", 1),
                            ("Khartoum|Gibt Es Nicht", "Todesopfer · political_violence", 3),
                            ("Narnia|Nirgendwo", "Todesopfer · political_violence", 4)):
            s.add(H(conflict="SUDAN", dataset="conflict-events-adm2", indicator=ind, admin1=key, value=v,
                    period_start=mo, source="ACLED via HDX HAPI"))
    s.add(H(conflict="SUDAN", dataset="conflict-events-adm2", indicator="Todesopfer · political_violence",
            admin1="North Darfur|Al Fasher", value=999, period_start=date(2026, 5, 1), source="x"))   # zu alt
    s.commit()
    s.close()
    r = c.get("/api/lage/sudan/points").json()
    assert r["mode"] == "districts" and r["since"] == "2026-08-01" and r["until"] == "2026-10-01"
    top = r["points"][0]
    assert top["location"] == "Al Fasher" and top["fatalities"] == 23 and top["civilian"] == 3 and top["level"] == 2
    assert any(p["level"] == 1 and p["location"] == "Khartoum" for p in r["points"])
    assert "geoBoundaries" in r["attribution"]
    page = c.get("/lage/sudan").text
    assert 'id="map"' in page and "August 2026 to October 2026" in page and "leaflet.js" in page
    assert "conflict-events-adm2" not in c.get("/lage/sudan/daten.csv").text            # ACLED not in the CSV
    assert 'id="map"' not in c.get("/lage/gaza").text                                    # no map without district data


def test_ai_texts_off_shows_only_figures(site, db):
    """Default (AI_TEXTS=false): no analysis, no AI note, no feed -- only figures and charts."""
    from app.pipeline import brief
    c, _ = site
    home = c.get("/").text
    assert "this week in context" not in home and "einordnung.rss" not in home
    g = c.get("/lage/gaza").text
    assert "This week in context" not in g and "AI-generated" not in g and "Summary GAZA" not in g
    assert "Reported casualties" in g and "<svg" in g
    assert "first summary" not in c.get("/lage/klima").text
    assert c.get("/feed/einordnung.rss").status_code == 404
    assert "uses no AI" in c.get("/methodik").text
    assert brief.generate(db) == 0
