"""Orte: Index aus den Daten, Suche, Ortsseiten, Bericht auf Knopfdruck, HAPI-Laenderliste, Sitemap."""
import json
import os
from datetime import date, datetime, timezone

import httpx
import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")


def add_afg(s):
    from app import models as m
    now = datetime.now(timezone.utc)

    def H(ds, ind, val, start, adm="", unit="Personen", src="Quelle X"):
        s.add(m.HumanitarianIndicator(conflict="AFG", dataset=ds, indicator=ind, admin1=adm, value=val, unit=unit,
                                      period_start=start, period_end=start, source=src, collected_at=now))
    for mo in (date(2026, 8, 1), date(2026, 9, 1), date(2026, 10, 1)):
        for adm, f in (("Kabul", 30), ("Hérat", 12)):
            H("conflict-events", "Todesopfer · political_violence", f, mo, adm, src="ACLED via HDX HAPI")
            H("conflict-events", "Ereignisse · political_violence", f / 3, mo, adm, unit="Ereignisse")
            H("conflict-events", "Todesopfer · civilian_targeting", f / 3, mo, adm)
        for dist, f in (("Kabul City", 20), ("Paghman", 10)):
            H("conflict-events-adm2", "Todesopfer · political_violence", f, mo, f"Kabul|{dist}")
            H("conflict-events-adm2", "Ereignisse · political_violence", f / 2, mo, f"Kabul|{dist}", unit="Ereignisse")
            H("conflict-events-adm2", "Todesopfer · civilian_targeting", f / 4, mo, f"Kabul|{dist}")
    for p, v in zip("12345", (1000, 800, 600, 200, 0)):
        H("food-security", f"IPC Phase {p} (aktuell)", v, date(2026, 3, 1), adm="Kabul", src="IPC via HDX HAPI")
        H("food-security", f"IPC Phase {p} (aktuell)", v * 10, date(2026, 3, 1), src="IPC via HDX HAPI")
    H("idps", "Binnenvertriebene · DTM", 4000, date(2026, 6, 1), adm="Kabul", src="IOM DTM via HDX HAPI")
    H("idps", "Binnenvertriebene · DTM", 900, date(2026, 6, 1), adm="Hérat", src="IOM DTM via HDX HAPI")
    H("humanitarian-needs", "Menschen in Not · Alle Sektoren", 9000, date(2026, 1, 1), src="OCHA HNO via HDX HAPI")
    H("funding", "Bedarf · HRP · AFG", 3e9, date(2026, 1, 1), adm="Afghanistan HRP 2026", unit="USD")
    H("funding", "Finanziert · HRP · AFG", 9e8, date(2026, 1, 1), adm="Afghanistan HRP 2026", unit="USD")
    s.add(m.Disaster(id="d1", name="Afghanistan: Floods - May 2026", category="flood", types="Flood",
                     status="past", event_date=date.today(), country="Afghanistan", iso3="AFG",
                     url="https://reliefweb.int/disaster/fl-1", collected_at=now))
    s.commit()


@pytest.fixture()
def world(site):
    from app import places
    c, factory = site
    s = factory()
    add_afg(s)
    places.index(s, refresh=True)
    s.close()
    yield c, factory
    places._INDEX.places = []


# ── Index und Suche ──

def test_index_comes_from_the_data(world):
    from app import places
    _, factory = world
    s = factory()
    idx = places.index(s)
    keys = {p.key for p in idx}
    assert {"AFG", "PSE", "SDN", "AFG/Kabul", "AFG/Hérat", "AFG/Kabul/Kabul City", "SDN/Nord"} <= keys
    assert "AFG/Afghanistan HRP 2026" not in keys and "SDN/Plan" not in keys       # Aufrufnamen sind keine Orte
    assert not any(p.code == "KLIMA" for p in idx)
    sdn = places.resolve(s, "sdn")
    assert sdn.code == "SUDAN" and sdn.crisis.slug == "sudan"
    herat = places.resolve(s, "afg", "herat")
    assert herat.admin1 == "Hérat" and herat.path == "/ort/afg/herat"
    assert places.resolve(s, "afg", "kabul", "kabul-city").level == 2
    assert places.resolve(s, "afg", "nowhere") is None and places.resolve(s, "zzz") is None
    assert [p.admin1 for p in places.children(s, places.resolve(s, "afg"))] == ["Hérat", "Kabul"]
    s.close()


def test_search_ranks_and_folds(world):
    from app import places
    _, factory = world
    s = factory()
    assert [p.key for p in places.search(s, "afgh")][:1] == ["AFG"]
    assert places.search(s, "Afghanistan", "en")[0].key == "AFG"
    assert places.search(s, "palästina")[0].key == "PSE" and places.search(s, "palestine")[0].key == "PSE"
    assert places.search(s, "herat")[0].key == "AFG/Hérat"
    assert places.search(s, "city")[0].key == "AFG/Kabul/Kabul City"
    kab = [p.key for p in places.search(s, "kabul")]
    assert kab[:2] == ["AFG/Kabul", "AFG/Kabul/Kabul City"]                  # Gebiet vor Kreis
    assert places.search(s, "a") == [] and places.search(s, "") == []
    s.close()


# ── Seiten ──

def test_search_page_api_and_nav(world):
    c, _ = world
    home = c.get("/").text
    assert 'href="/suche"' in home and 'id="ps-q"' in home and "search.js" in home
    page = c.get("/suche?q=kabul").text
    assert "Results for “kabul”" in page and 'href="/ort/afg/kabul"' in page and 'href="/ort/afg/kabul/kabul-city"' in page
    assert "All countries" in page and ">Afghanistan</a>" in page and "crisis page" in page
    assert "No place found" in c.get("/suche?q=atlantis").text
    api = c.get("/api/orte?q=kab").json()
    assert api[0] == {"name": "Kabul", "context": "Afghanistan", "level": 1, "url": "/ort/afg/kabul"}
    assert api[1]["context"] == "Kabul, Afghanistan"
    assert 'data-api="/api/orte?lang=en"' in home
    en = c.get("/api/orte?q=pal&lang=en").json()
    assert en[0]["name"] == "Palestine" and en[0]["url"] == "/ort/pse"
    assert c.get("/api/orte?q=" + "x" * 500).status_code == 200


def test_country_area_district_pages(world):
    c, _ = world
    r = c.get("/ort/afg")
    assert r.status_code == 200
    t = r.text
    assert "<h1>Afghanistan</h1>" in t and "Deaths by area" in t and "UN appeals" in t
    assert "need humanitarian aid" in t and 'id="vertreibung"' in t
    assert 'href="/ort/afg/kabul"' in t and "Afghanistan: Floods - May 2026" in t
    assert "reliefweb.int/country/afg" in t
    area = c.get("/ort/afg/kabul").text
    assert "<h1>Kabul</h1>" in area and "Deaths by district" in area and "Kabul City" in area
    assert 'href="/ort/afg/kabul/paghman"' in area and "Afghanistan: Floods" not in area
    dist = c.get("/ort/afg/kabul/kabul-city").text
    assert "<h1>Kabul City</h1>" in dist and "twelve months or so" in dist and 'href="/ort/afg/kabul"' in dist
    assert c.get("/ort/afg/nowhere").status_code == 404 and c.get("/ort/").status_code == 404
    assert c.get("/ort/a/b/c/d").status_code == 404
    red = c.get("/ort/sdn", follow_redirects=False)
    assert red.status_code == 302 and red.headers["location"] == "/lage/sudan"
    assert c.get("/en/ort/sdn", follow_redirects=False).headers["location"] == "/ort/sdn"
    sdn_area = c.get("/ort/sdn/nord").text
    assert 'href="/lage/sudan"' in sdn_area and "to the crisis page Sudan" in sdn_area
    en = c.get("/ort/afg/herat").text
    assert "<h1>Hérat</h1>" in en and "Area" in en


def test_area_queries_are_filtered(world):
    from app import data
    _, factory = world
    s = factory()
    assert data.ipc(s, "AFG", admin1="Kabul")["current"]["phases"]["1"] == 1000
    assert data.ipc(s, "AFG")["current"]["phases"]["1"] == 10000                 # landesweit, nicht summiert
    assert data.idps(s, "AFG", admin1="Hérat")["latest"]["value"] == 900
    reg = data.violence_regions(s, "AFG", admin1="Kabul")
    assert [r["label"] for r in reg["items"]] == ["Kabul City", "Paghman"] and reg["items"][0]["fatalities"] == 60
    v = data.violence_monthly(s, "AFG", admin1="Kabul|Kabul City", dataset="conflict-events-adm2")
    assert [p["fatalities"] for p in v] == [20, 20, 20]
    s.close()


# ── Faktenblaetter, Berichte, Schnittstelle ──

def run_facts(factory, now=None):
    from app.pipeline import place_facts
    s = factory()
    st = place_facts.refresh(s, now=now)
    s.close()
    return st


def test_factsheets_version_only_on_change(world):
    from sqlalchemy import func, select
    from app import models as m
    from app.pipeline import place_facts
    _, factory = world
    st = run_facts(factory, datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert st["new"] >= 10 and st["changed"] == 0
    s = factory()
    sheet = json.loads(place_facts.latest(s, "AFG/Kabul").facts)
    assert sheet["place"]["level"] == "area" and sheet["place"]["country_de"] == "Afghanistan"
    ind = sheet["indicators"]
    assert set(ind) == {"violence", "violence_by_area", "food_security", "internally_displaced"}
    assert ind["food_security"]["phases"]["1"] == 1000 and ind["internally_displaced"]["people"] == 4000
    assert ind["violence"]["monthly"][-1] == {"month": "2026-10", "events": 10, "fatalities": 30,
                                              "civilian_targeting_fatalities": 10}
    country = json.loads(place_facts.latest(s, "AFG").facts)["indicators"]
    assert country["appeal_funding"]["years"][0]["funded_pct"] == 30 and country["weather_disasters"]["count"] == 1
    n_before = s.scalar(select(func.count(m.PlaceFacts.id)))
    s.close()
    st = run_facts(factory, datetime(2026, 12, 2, tzinfo=timezone.utc))           # nichts geaendert
    assert st["new"] == 0 and st["changed"] == 0 and st["unchanged"] >= 10
    s = factory()
    assert s.scalar(select(func.count(m.PlaceFacts.id))) == n_before
    row = place_facts.latest(s, "AFG/Kabul")
    assert row.valid_from.day == 1 and row.checked_at.day == 2
    s.add(m.HumanitarianIndicator(conflict="AFG", dataset="idps", indicator="Binnenvertriebene · DTM", admin1="Kabul",
                                  value=5000, period_start=date(2026, 11, 1), period_end=date(2026, 11, 1),
                                  source="IOM DTM via HDX HAPI", collected_at=datetime.now(timezone.utc)))
    s.commit()
    s.close()
    st = run_facts(factory, datetime(2026, 12, 3, tzinfo=timezone.utc))
    assert st["changed"] >= 2                                                    # Kabul und Afghanistan
    s = factory()
    assert json.loads(place_facts.latest(s, "AFG/Kabul").facts)["indicators"]["internally_displaced"]["people"] == 5000
    s.close()


def test_weekly_reports_only_for_changed_sheets(world, monkeypatch, ai_on):
    from app.config import get_settings
    from app.pipeline import place_reports
    c, factory = world
    run_facts(factory)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-test")
    sent = []

    def fake(reqs):
        sent.extend(reqs)
        out = {}
        for r in reqs:
            name = json.loads(r["messages"][0]["content"])["place"]["key"]
            out[r["custom_id"]] = json.dumps({"de": f"Bericht {name}: " + "Zahl " * 12, "en": f"Report {name}: " + "x " * 20})
        return out
    s = factory()
    n = place_reports.run(s, submit=fake)
    assert n == len(sent) >= 10 and sent[0]["model"] == get_settings().report_model
    assert json.loads(sent[0]["messages"][0]["content"])["place"]["level"] == "country"    # Laender zuerst
    assert "Faktenblatt" in sent[0]["system"]
    sent.clear()
    assert place_reports.run(s, submit=fake) == 0 and not sent                    # nichts geaendert, nichts bezahlt
    s.close()
    page = c.get("/ort/afg/kabul").text
    assert "Report AFG/Kabul" in page and "AI" in page and "Newer figures" not in page
    s = factory()
    from app import models as m
    s.add(m.HumanitarianIndicator(conflict="AFG", dataset="idps", indicator="Binnenvertriebene · DTM", admin1="Kabul",
                                  value=7000, period_start=date(2026, 11, 1), period_end=date(2026, 11, 1),
                                  source="IOM DTM via HDX HAPI", collected_at=datetime.now(timezone.utc)))
    s.commit()
    s.close()
    run_facts(factory)
    assert "Newer figures" in c.get("/ort/afg/kabul").text
    s = factory()
    place_reports.run(s, submit=fake)
    assert {json.loads(r["messages"][0]["content"])["place"]["key"] for r in sent} == {"AFG", "AFG/Kabul"}
    s.close()


def test_reports_off_without_key(world, monkeypatch):
    from app.config import get_settings
    from app.pipeline import place_reports
    _, factory = world
    run_facts(factory)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    s = factory()
    assert place_reports.run(s, submit=lambda r: 1 / 0) == 0
    s.close()


def test_page_shows_version_downloads_and_pending_report(world, ai_on):
    c, factory = world
    assert "no fact sheet for this place yet" in c.get("/ort/afg/herat").text
    run_facts(factory)
    page = c.get("/ort/afg/herat").text
    assert "Figures as of" in page and 'href="/ort/afg/herat/daten.csv"' in page
    assert "/api/v1/ort/afg/herat" in page and "next weekly run" in page
    assert c.post("/ort/afg/herat/bericht").status_code in (404, 405)


def test_api_and_downloads(world, monkeypatch):
    from app.config import get_settings
    c, factory = world
    run_facts(factory)
    idx = c.get("/api/v1").json()
    assert idx["version"] == 1 and "/api/v1/orte" in idx["endpoints"]["places"]
    r = c.get("/api/v1/orte?iso3=afg&level=1")
    assert r.headers["access-control-allow-origin"] == "*"
    assert [p["key"] for p in r.json()["places"]] == ["AFG/Hérat", "AFG/Kabul"]
    assert r.json()["places"][0]["api"].endswith("/api/v1/ort/afg/herat")
    assert c.get("/api/v1/orte?q=kabul").json()["places"][0]["key"] == "AFG/Kabul"
    one = c.get("/api/v1/ort/afg/kabul").json()
    assert one["place"]["level"] == "area" and one["version"]["id"] > 0
    assert "violence" not in one["facts"]["indicators"] and "ACLED" in one["facts"]["omitted"]["violence"]
    assert one["facts"]["indicators"]["food_security"]["phase3_plus"] == 800
    monkeypatch.setattr(get_settings(), "api_include_acled", True)
    assert "violence" in c.get("/api/v1/ort/afg/kabul").json()["facts"]["indicators"]
    monkeypatch.setattr(get_settings(), "api_include_acled", False)
    hist = c.get("/api/v1/ort/afg/kabul/verlauf").json()
    assert hist["key"] == "AFG/Kabul" and len(hist["versions"]) == 1
    vid = hist["versions"][0]["id"]
    assert c.get(f"/api/v1/ort/afg/kabul/version/{vid}").json()["version"]["id"] == vid
    assert c.get(f"/api/v1/ort/afg/herat/version/{vid}").status_code == 404     # Fassung eines anderen Ortes
    assert c.get("/api/v1/ort/afg/nowhere").status_code == 404
    sdn = c.get("/api/v1/ort/sdn").json()                                         # Krisenland: Daten, keine Weiterleitung
    assert sdn["place"]["key"] == "SDN" and sdn["facts"]["indicators"]["people_in_need"]["people"] == 5000
    csv = c.get("/ort/afg/kabul/daten.csv")
    assert csv.status_code == 200 and "crisisindata-afg-kabul.csv" in csv.headers["content-disposition"]
    body = csv.text
    assert "food_security,phase3_plus,,2026-03-01/2026-03-01,800,people,IPC via HDX HAPI" in body
    assert ",violence,omitted," in body and "political" not in body
    js = c.get("/ort/afg/kabul/daten.json")
    assert js.status_code == 200 and json.loads(js.text)["place"]["key"] == "AFG/Kabul"


def test_press_page_and_footer(site):
    c, _ = site
    p = c.get("/presse").text
    assert "For journalists" in p and "/api/v1/orte" in p and "ACLED restricts redistribution" in p
    assert 'href="/presse"' in c.get("/").text
    assert "/presse</loc>" in c.get("/sitemap.xml").text


# ── HAPI-Laenderliste ──

class HS:
    hapi_base_url = "https://hapi.test/api/v2"
    hapi_app_identifier = "x"
    hapi_dataset_list = ["idps"]
    hapi_countries = "auto"


def test_hapi_country_codes(monkeypatch):
    from app.collectors.hapi_collector import FALLBACK_HRP, HapiCollector

    def ok(req):
        assert req.url.path.endswith("/metadata/location") and req.url.params["has_hrp"] == "true"
        return httpx.Response(200, json={"data": [{"code": "AFG"}, {"code": "SDN"}, {"code": "HTI"}, {"code": "PSE"}]})
    hc = HapiCollector(client=None, settings=HS())
    codes = hc.country_codes(httpx.Client(transport=httpx.MockTransport(ok)))
    assert codes[:2] == [("GAZA", "PSE"), ("SUDAN", "SDN")]
    assert ("AFG", "AFG") in codes and ("HTI", "HTI") in codes
    assert ("SDN", "SDN") not in codes and ("PSE", "PSE") not in codes        # schon als Krise dabei
    fail = hc.country_codes(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    assert {iso for _, iso in fail} >= set(FALLBACK_HRP)

    class Only(HS):
        hapi_countries = "afg, hti ,x1"
    assert HapiCollector(settings=Only()).country_codes(None)[-2:] == [("AFG", "AFG"), ("HTI", "HTI")]

    class Off(HS):
        hapi_countries = ""
    assert all(code == "GAZA" or code == "SUDAN" or code in ("COD", "MMR", "YEM", "UKR")
               for code, _ in HapiCollector(settings=Off()).country_codes(None))


def test_hapi_run_stores_extra_country_under_iso3(site):
    from sqlalchemy import select
    from app.collectors.hapi_collector import HapiCollector
    from app.models import HumanitarianIndicator as H

    class One(HS):
        hapi_countries = "AFG"

    def handler(req):
        loc = req.url.params.get("location_code")
        return httpx.Response(200, json={"data": [{"location_code": loc, "admin1_name": "Kabul", "population": 7,
                                                   "reference_period_start": "2026-06-01",
                                                   "reference_period_end": "2026-06-30",
                                                   "assessment_type": "BA"}]})
    _, factory = site
    s = factory()
    HapiCollector(client=httpx.Client(transport=httpx.MockTransport(handler)), settings=One()).run(s)
    codes = set(s.scalars(select(H.conflict).where(H.dataset == "idps", H.admin1 == "Kabul")))
    assert "AFG" in codes and "GAZA" in codes
    s.close()


def test_sitemap_lists_places(world):
    c, _ = world
    xml = c.get("/sitemap.xml").text
    assert "/ort/afg</loc>" in xml and "/ort/afg/kabul</loc>" in xml and "/suche</loc>" in xml
    assert "/ort/sdn</loc>" not in xml and "/ort/afg/kabul/kabul-city</loc>" not in xml
    assert "/en/" not in xml


def test_place_page_without_ai_texts(world):
    c, factory = world
    run_facts(factory)
    page = c.get("/ort/afg/herat").text
    assert "Figures as of" in page and "next weekly run" not in page and "AI-generated" not in page
    assert c.get("/api/v1/ort/afg/herat").json()["reports"] == {}
