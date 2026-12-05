"""Klimakrise: Parser, Collector (ohne Netz), Abfragen, Seite /lage/klima, Karte, CSV, Feed, Einordnung."""
import json
import os
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest

os.environ.setdefault("DATABASE_URL", "sqlite://")

GISTEMP = """Land-Ocean: Global Means
Year,Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec,J-D,D-N,DJF,MAM,JJA,SON
1880,-.18,-.24,-.09,-.16,-.10,-.21,-.18,-.10,-.15,-.24,-.22,-.18,-.17,***,***,-.12,-.16,-.20
1881,-.20,-.14,.03,.05,.06,-.19,.00,-.04,-.16,-.22,-.19,-.07,-.09,-.10,-.17,.04,-.07,-.19
{mid}2024,1.24,1.44,1.39,1.31,1.17,1.23,1.21,1.29,1.25,1.33,1.33,1.21,1.28,1.29,1.32,1.29,1.24,1.30
2025,1.36,1.26,1.35,1.23,1.10,1.06,1.03,1.10,1.07,1.21,1.17,1.13,1.17,1.18,1.27,1.23,1.06,1.15
2026,1.10,1.20,1.30,***,***,***,***,***,***,***,***,***,***,***,1.15,***,***,***
"""
GISTEMP = GISTEMP.replace("{mid}", "".join(
    f"{y}," + ",".join(["***"] * 12) + f",{0.4 + 0.02 * (y - 1991):.2f},***,***,***,***,***\n" for y in range(1991, 2024)))


def _era5_csv():
    today = date.today()
    d, rows = date(2023, 1, 1), []
    vals = {2023: 0.6, 2024: 0.72, 2025: 0.6, 2026: 0.65}
    while d <= today - timedelta(days=2):
        v = vals.get(d.year, 0.65)
        rows.append(f"{d.isoformat()},{14 + v:.2f},14.00,{v:.2f},FINAL")
        d += timedelta(days=1)
    return ("# Daily global mean 2m temperature, ERA5, C3S/ECMWF\n"
            "# Anomalies relative to 1850-1900 can be obtained by adding 0.88 °C\n"
            "date,2t,clim_91-20,ano_91-20,status\n" + "\n".join(rows) + "\n")


ERA5 = _era5_csv()

CO2 = """# --------------------------------------------------------------------
# USE OF NOAA GML DATA
# --------------------------------------------------------------------
year,month,decimal date,average,deseasonalized,ndays,sdev,unc
1958,3,1958.2027,315.71,314.44,-1,-9.99,-0.99
2025,1,2025.0417,{jan},425.03,31,0.40,0.14
""" + "".join(f"2025,{m},2025.5,{424 + m / 10:.2f},425.00,30,0.40,0.14\n" for m in range(2, 13)) + \
    "2026,1,2026.0417,428.40,428.10,30,0.41,0.15\n2026,2,2026.1250,-99.99,-99.99,-1,-9.99,-0.99\n"
CO2 = CO2.replace("{jan}", "424.10")

SEAICE_V3 = """year, mo,    data-type, region, extent,   area
 1979,  9,      NASA,      N,   7.05,   4.58
 1980,  9,      NASA,      N,   7.67,   4.87
 2012,  9,     Goddard,    N,   3.57,   2.41
 2025,  9,     NRTSI-G,    N,   4.75,   3.20
 1986,  9,       -9999,    N,  -9999,  -9999
"""


def rw_disaster(i, name, primary, types, iso3, country, lat, lon, status="current", days_ago=10):
    when = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT00:00:00+00:00")
    return {"id": i, "fields": {
        "name": name, "glide": f"FL-2026-{i}", "status": status, "date": {"event": when, "created": when},
        "primary_type": {"name": primary}, "type": [{"name": t} for t in types],
        "primary_country": {"name": country, "iso3": iso3.lower()},
        "country": [{"name": country}], "url_alias": f"https://reliefweb.int/disaster/{i}"}}


DISASTERS = [
    rw_disaster(1, "Pakistan: Floods - Jul 2026", "Flood", ["Flood", "Flash Flood"], "PAK", "Pakistan", 30.0, 70.0),
    rw_disaster(2, "Philippines: Typhoon X - Nov 2026", "Tropical Cyclone", ["Tropical Cyclone", "Flood"], "PHL",
                "Philippines", 12.0, 122.0, status="alert", days_ago=3),
    rw_disaster(3, "Somalia: Drought - 2026", "Drought", ["Drought"], "SOM", "Somalia", 6.0, 46.0, status="past",
                days_ago=200),
    rw_disaster(4, "Pakistan: Heat Wave - Jun 2026", "Heat Wave", ["Heat Wave"], "PAK", "Pakistan", 30.0, 70.0,
                status="past", days_ago=150),
    rw_disaster(5, "Türkiye: Earthquake - 2026", "Earthquake", ["Earthquake"], "TUR", "Türkiye", 39.0, 35.0),
]

IDMC = [
    {"iso3": "PAK", "country": "Pakistan", "displacement_type": "Disaster", "role": "Recommended figure",
     "category": "Weather related", "figure": 50000, "displacement_date": "2026-08-03"},
    {"iso3": "PAK", "country": "Pakistan", "displacement_type": "Disaster", "role": "Recommended figure",
     "category": "Weather related", "figure": 10000, "displacement_date": "2026-08-20"},
    {"iso3": "PHL", "country": "Philippines", "displacement_type": "Disaster", "role": "Recommended figure",
     "category": "Weather related", "figure": 30000, "displacement_date": "2026-11-01"},
    {"iso3": "PHL", "country": "Philippines", "displacement_type": "Disaster", "role": "Triangulation",
     "category": "Weather related", "figure": 99999, "displacement_date": "2026-11-01"},
    {"iso3": "SDN", "country": "Sudan", "displacement_type": "Conflict", "role": "Recommended figure",
     "figure": 70000, "displacement_date": "2026-11-01"},
    {"iso3": "TUR", "country": "Türkiye", "displacement_type": "Disaster", "role": "Recommended figure",
     "category": "Geophysical", "figure": 5000, "displacement_date": "2026-10-01"},
]


def transport(seaice_v4_missing=True, fail=()):
    def handler(req: httpx.Request):
        u = str(req.url)
        for f in fail:
            if f in u:
                return httpx.Response(500)
        if "GLB.Ts+dSST" in u or "GLB.Ts%2BdSST" in u:
            return httpx.Response(200, text=GISTEMP)
        if "climatepulse" in u:
            return httpx.Response(200, text=ERA5)
        if "co2_mm_mlo" in u:
            return httpx.Response(200, text=CO2)
        if "v4.0" in u and seaice_v4_missing:
            return httpx.Response(404)
        if "N_09_extent" in u:
            return httpx.Response(200, text=SEAICE_V3)
        if "reliefweb" in u:
            body = json.loads(req.content)
            assert req.url.params["appname"] == "crisisindata-test"
            assert {"field": "type.name", "operator": "OR"}.items() <= body["filter"]["conditions"][0].items()
            assert "Earthquake" not in body["filter"]["conditions"][0]["value"]
            assert not any("location" in f for f in body["fields"]["include"])     # gibt es bei Katastrophen nicht
            return httpx.Response(200, json={"data": DISASTERS})
        if "idmc" in u:
            assert req.url.params["client_id"] == "abc"
            return httpx.Response(200, json=IDMC)
        return httpx.Response(404)
    return httpx.MockTransport(handler)


class S:
    reliefweb_appname = "crisisindata-test"
    climate_disaster_days = 365
    idmc_client_id = "abc"
    climate_enabled = True


@pytest.fixture()
def db(site):
    _, factory = site
    s = factory()
    yield s
    s.close()


@pytest.fixture()
def loaded(site):
    from app.collectors.climate_collector import ClimateCollector
    c, factory = site
    s = factory()
    n = ClimateCollector(client=httpx.Client(transport=transport()), settings=S()).run(s)
    s.close()
    assert n > 0
    return c, factory


# ── Parser ──

def test_parse_gistemp_months_and_complete_years():
    from app.collectors.climate_collector import IND_TEMP_MONTH, IND_TEMP_YEAR, parse_gistemp
    rows = parse_gistemp(GISTEMP)
    years = {r["period_start"].year: r["value"] for r in rows if r["indicator"] == IND_TEMP_YEAR}
    assert {y: years[y] for y in (1880, 1881, 2024, 2025)} == {1880: -0.17, 1881: -0.09, 2024: 1.28, 2025: 1.17}
    assert 2026 not in years                                                       # noch unvollstaendig
    months_2026 = [r for r in rows if r["indicator"] == IND_TEMP_MONTH and r["period_start"].year == 2026]
    assert [r["value"] for r in months_2026] == [1.10, 1.20, 1.30]
    assert months_2026[1]["period_end"] == date(2026, 2, 28) and rows[0]["unit"] == "°C"
    assert all(r["conflict"] == "KLIMA" for r in rows)
    with pytest.raises(ValueError):
        parse_gistemp("kaputt")


def test_parse_co2_and_seaice():
    from app.collectors.climate_collector import parse_co2, parse_seaice
    co2 = parse_co2(CO2)
    assert co2[0]["value"] == 315.71 and co2[0]["period_start"] == date(1958, 3, 1)
    assert co2[-1]["period_start"] == date(2026, 1, 1)                           # -99.99 verworfen
    ice = parse_seaice(SEAICE_V3)
    assert [(r["period_start"].year, r["value"]) for r in ice] == [(1979, 7.05), (1980, 7.67), (2012, 3.57), (2025, 4.75)]
    assert ice[0]["unit"] == "Mio. km²"


def test_parse_disaster_categories_and_idmc():
    from app.collectors.climate_collector import aggregate_idmc, parse_disaster
    d = parse_disaster(DISASTERS[1])
    assert d["category"] == "storm" and d["types"] == "Tropical Cyclone, Flood" and d["iso3"] == "PHL"
    assert 5 < d["latitude"] < 20 and 117 < d["longitude"] < 127 and d["url"].startswith("https://reliefweb.int/")
    assert parse_disaster(DISASTERS[4]) is None                                   # Erdbeben: nicht wetterbedingt
    rows = aggregate_idmc(IDMC)
    got = {(r["admin1"], r["period_start"]): r["value"] for r in rows}
    assert got == {("Pakistan", date(2026, 8, 1)): 60000, ("Philippines", date(2026, 11, 1)): 30000}


# ── Collector ──

def test_collector_stores_series_and_disasters(loaded):
    from sqlalchemy import func, select
    from app.models import Disaster, HumanitarianIndicator as H
    _, factory = loaded
    s = factory()
    sets = dict(s.execute(select(H.dataset, func.count()).where(H.conflict == "KLIMA").group_by(H.dataset)).all())
    assert sets["temperature"] > 50 and sets["co2"] == 14 and sets["sea-ice"] == 4 and sets["disaster-displacement"] == 2
    assert s.scalar(select(func.count(Disaster.id))) == 4
    # zweiter Lauf: Upsert, keine Dubletten
    from app.collectors.climate_collector import ClimateCollector
    ClimateCollector(client=httpx.Client(transport=transport()), settings=S()).run(s)
    assert s.scalar(select(func.count(Disaster.id))) == 4
    assert s.scalar(select(func.count(H.id)).where(H.conflict == "KLIMA", H.dataset == "sea-ice")) == 4
    s.close()


def test_collector_survives_failing_source(site):
    from sqlalchemy import func, select
    from app.collectors.climate_collector import ClimateCollector
    from app.models import Disaster, HumanitarianIndicator as H
    _, factory = site
    s = factory()

    class NoKeys(S):
        idmc_client_id = ""
        reliefweb_appname = ""
    ClimateCollector(client=httpx.Client(transport=transport(fail=("gistemp",))), settings=NoKeys()).run(s)
    assert s.scalar(select(func.count(H.id)).where(H.dataset == "temperature")) == 0
    assert s.scalar(select(func.count(H.id)).where(H.dataset == "co2")) == 14
    assert s.scalar(select(func.count(Disaster.id))) == 0
    s.close()


# ── Abfragen ──

def test_climate_queries(loaded):
    from app import climate
    _, factory = loaded
    s = factory()
    t = climate.temperature(s)
    assert t["ytd"] == {"year": 2026, "months": 3, "value": 1.2}
    assert t["warmest"] == {"year": 2024, "value": 1.28} and t["early"] == -0.13
    c = climate.co2(s)
    assert c["latest"]["value"] == 428.4 and c["latest"]["delta"] == 4.3
    assert [y["x"].year for y in c["years"]] == [2025]                           # nur volle Jahre
    ice = climate.sea_ice(s)
    assert ice["lowest"] == {"year": 2012, "value": 3.57} and ice["loss_pct"] == 33
    dis = climate.disasters(s, lang="en")
    assert dis["total"] == 4 and dis["ongoing"] == 2 and dis["n_countries"] == 3
    assert dis["countries"][0] == {"label": "Pakistan", "value": 2}
    assert {x["label"] for x in dis["by_category"]} == {"Flood", "Storm", "Drought", "Heat wave"}
    assert climate.disasters(s, days=30)["total"] == 2
    disp = climate.displacement(s)
    assert disp["total"] == 90000 and disp["items"][0]["label"] == "Pakistan"
    keys = [x["key"] for x in climate.page(s, "de")["tiles"]]
    assert keys == ["climate.tile_copernicus_ytd", "climate.tile_ytd", "climate.tile_co2", "climate.tile_ice", "climate.tile_disasters",
                    "climate.tile_displaced"]
    f = climate.facts(s)
    assert f["temperatur"]["waermstes_jahr"]["year"] == 2024 and f["co2"]["wert"] == 428.4
    assert f["katastrophen_letzte_30_tage"]["anzahl"] == 2 and "Klimawandel" in f["katastrophen_letzte_30_tage"]["hinweis"]
    s.close()


def test_diverging_chart():
    from app import charts
    pts = [{"x": date(1880 + i, 1, 1), "value": v} for i, v in enumerate((-0.3, -0.1, 0.0, 0.4, 1.3))]
    html = str(charts.diverging(pts, "value", "de", label="Abweichung"))
    assert 'class="c1"' in html and 'class="w4"' in html and 'class="w0"' in html
    assert "+1,30 °C" in html and "−0,30 °C" in html and "<table" in html
    assert str(charts.diverging([], "value", "de", label="x")) == ""
    assert charts.deg(1.234, "en", 1) == "+1.2°C"


# ── Seiten ──

def test_climate_page_and_nav(loaded):
    c, _ = loaded
    r = c.get("/lage/klima")
    assert r.status_code == 200
    page = r.text
    assert "<h1>Klimakrise</h1>" in page and 'class="detail klima"' in page
    assert "+1,20 °C" in page and "gegenüber 1951–1980" in page                 # Kachel laufendes Jahr
    assert "428,4<span class=\"u\"> ppm</span>" in page and "4,3 ppm mehr als ein Jahr zuvor" in page
    assert "4,75<span class=\"u\"> Mio. km²</span>" in page and "33 % weniger als 1979" in page
    assert 'class="chart diverging"' in page and "welt.geojson" in page and "leaflet.js" in page
    assert "Philippines: Typhoon X" in page and "Earthquake" not in page
    assert "Vertreibungen durch wetterbedingte Katastrophen" in page
    assert 'href="/lage/klima"' in c.get("/").text and "Globale Temperaturabweichung je Jahr" in c.get("/").text
    en = c.get("/en/lage/klima").text
    assert "<h1>Climate crisis</h1>" in en and "+1.20°C" in en and "4.75<span class=\"u\"> million km²</span>" in en and "Heat wave" in en
    assert '"flood": "Flood"' in en and '"ongoing": "current"' in en                  # Beschriftung der Karte


def test_climate_page_without_data(site):
    c, _ = site
    r = c.get("/lage/klima")
    assert r.status_code == 200
    assert "Noch keine Katastrophen geladen" in r.text and 'id="map"' not in r.text
    assert c.get("/api/lage/klima/points").json()["points"] == []


def test_climate_points_csv_feed_sitemap(loaded):
    from app.models import Brief
    c, factory = loaded
    r = c.get("/api/lage/klima/points").json()
    assert r["mode"] == "disasters" and len(r["points"]) == 4 and "ReliefWeb" in r["attribution"]
    p = next(x for x in r["points"] if x["name"].startswith("Philippines"))
    assert p["category"] == "storm" and p["ongoing"] is True
    csv = c.get("/lage/klima/daten.csv")
    assert csv.status_code == 200 and "crisisindata-klima.csv" in csv.headers["content-disposition"]
    assert "co2" in csv.text and "sea-ice" in csv.text and "conflict-events" not in csv.text
    s = factory()
    s.add(Brief(conflict="KLIMA", week_start=date(2026, 11, 30), lang="de", text="Klima **deutsch**"))
    s.commit()
    s.close()
    feed = c.get("/feed/einordnung.rss?lang=de").text
    assert "Klimakrise: Woche ab" in feed and "/lage/klima#brief-h" in feed
    only = c.get("/feed/einordnung.rss?lang=de&region=klima").text
    assert "Klimakrise" in only and "Gaza und Westjordanland:" not in only
    assert "Klima <strong>deutsch</strong>" in c.get("/lage/klima").text
    assert "/lage/klima</loc>" in c.get("/sitemap.xml").text


def test_climate_can_be_disabled(site, monkeypatch):
    from app.config import get_settings
    c, _ = site
    monkeypatch.setattr(get_settings(), "climate_enabled", False)
    assert c.get("/lage/klima").status_code == 404
    assert 'href="/lage/klima"' not in c.get("/").text
    assert "/lage/klima" not in c.get("/sitemap.xml").text


def test_brief_includes_climate(loaded, monkeypatch):
    from app.pipeline import brief
    _, factory = loaded
    seen = {}

    def fake(reqs):
        for r in reqs:
            seen[r["custom_id"]] = r["system"]
        return {r["custom_id"]: json.dumps({"de": "Text " * 20, "en": "Text " * 20}) for r in reqs}
    monkeypatch.setattr(brief, "submit_and_wait", fake)
    s = factory()
    n = brief.generate(s, force=True, today=date(2026, 12, 7))
    s.close()
    assert "brief-KLIMA" in seen and "Klimakrise" in seen["brief-KLIMA"] and "Klimakrise" not in seen["brief-GAZA"]
    assert n >= 1


def test_health_has_climate_stages(loaded):
    from app import health
    _, factory = loaded
    s = factory()
    rep = health.build_report(s)
    st = {x.key: x.status for x in rep.stages}
    assert st["climate"] == "ok" and st["disasters"] == "ok"
    s.close()


# ── Copernicus ERA5 ──

def test_parse_era5_years_months_days():
    from app.collectors.climate_collector import IND_ERA5, era5_offset, parse_era5
    assert era5_offset(ERA5) == 0.88 and era5_offset("# nichts\n") == 0.88
    assert era5_offset("# relative to 1850-1900: add 0,9 °C\n") == 0.9
    rows = parse_era5(ERA5)
    yr = {r["period_start"].year: r["value"] for r in rows if r["indicator"] == IND_ERA5[("year", "pi")]}
    assert yr == {2023: 1.48, 2024: 1.6, 2025: 1.48}                                # 2026 unvollstaendig
    y91 = {r["period_start"].year: r["value"] for r in rows if r["indicator"] == IND_ERA5[("year", "91")]}
    assert y91[2024] == 0.72
    days = [r for r in rows if r["indicator"] == IND_ERA5[("day", "pi")]]
    assert len(days) <= 731 and days[-1]["period_start"] == date.today() - timedelta(days=2)
    assert all(r["dataset"] == "temperature-era5" and r["source"].startswith("Copernicus") for r in rows)
    with pytest.raises(ValueError):
        parse_era5("date,foo\n2024-01-01,1\n")


def test_era5_queries_and_comparison(loaded):
    from app import climate
    _, factory = loaded
    s = factory()
    e = climate.era5(s)
    assert e["above_15"] == [2024] and e["warmest"] == {"year": 2024, "value": 1.6}
    assert e["ytd"]["year"] == date.today().year and e["ytd"]["value"] == 1.53
    assert e["latest_day"]["value"] == 1.53
    cmp = climate.compare(s)
    assert [r["year"] for r in cmp["rows"]] == [2023, 2024, 2025]
    assert cmp["rows"][1] == {"year": 2024, "nasa": 0.59, "era5": 0.72, "diff": 0.13}
    assert cmp["max_diff"] == 0.25
    tiles = climate.page(s, "de")["tiles"]
    assert tiles[0]["key"] == "climate.tile_copernicus_ytd" and tiles[1]["key"] == "climate.tile_ytd"
    home = climate.card(s, "de")["tiles"]
    assert [x["key"] for x in home] == ["climate.tile_copernicus_ytd", "climate.tile_co2", "climate.tile_ice",
                                        "climate.tile_disasters"]
    f = climate.facts(s)
    assert f["temperatur_copernicus"]["jahre_ueber_1_5_grad"] == [2024] and "20 Jahre" in f["temperatur_copernicus"]["hinweis"]
    s.close()


def test_era5_section_on_page(loaded):
    c, _ = loaded
    page = c.get("/lage/klima").text
    assert 'id="copernicus"' in page and "Gegenüber vorindustriell (Copernicus)" in page
    assert 'class="ref"' in page and "1,5 °C</em>" in page
    assert "2024 mit <span class=\"fig\">+1,60 °C</span>" in page and "in 1 von 3 Jahren" in page
    assert "Beide Quellen im Vergleich, gegenüber 1991–2020" in page and "um höchstens 0,25 °C" in page
    assert "gegenüber 1850–1900" in page
    en = c.get("/en/lage/klima").text
    assert "Compared with pre-industrial (Copernicus)" in en and "1.5°C</em>" in en


def test_era5_old_daily_values_are_pruned(loaded):
    from sqlalchemy import func, select
    from app.collectors.climate_collector import IND_ERA5, ClimateCollector
    from app.models import HumanitarianIndicator as H
    _, factory = loaded
    s = factory()
    s.add(H(conflict="KLIMA", dataset="temperature-era5", indicator=IND_ERA5[("day", "pi")], admin1="",
            value=1.0, period_start=date(2020, 1, 1), source="x"))
    s.commit()
    ClimateCollector(client=httpx.Client(transport=transport()), settings=S()).run(s)
    assert s.scalar(select(func.count(H.id)).where(H.period_start == date(2020, 1, 1),
                                                   H.dataset == "temperature-era5")) == 0
    s.close()


def test_country_points_cover_reliefweb_countries():
    from app.collectors.climate_collector import country_point
    lat, lon = country_point("fra")
    assert 42 < lat < 51 and -5 < lon < 8                       # Festland, nicht Franzoesisch-Guayana
    lat, lon = country_point("USA")
    assert 25 < lat < 49 and -125 < lon < -66                   # nicht Alaska
    for iso in ("PAK", "PHL", "SOM", "BGD", "NGA", "BRA", "MOZ", "AFG", "KEN", "VNM", "ETH", "PSE", "SDN", "XKX"):
        assert country_point(iso) != (None, None), iso
    assert country_point("XXX") == (None, None) and country_point(None) == (None, None)


def test_reliefweb_error_is_logged(site, caplog):
    from app.collectors.climate_collector import ClimateCollector

    def handler(req):
        if "reliefweb" in str(req.url):
            return httpx.Response(400, json={"error": {"message": "Unknown field"}})
        return httpx.Response(404)
    _, factory = site
    s = factory()
    ClimateCollector(client=httpx.Client(transport=httpx.MockTransport(handler)), settings=S()).run(s)
    s.close()
    assert "ReliefWeb antwortet 400" in caplog.text and "Unknown field" in caplog.text
