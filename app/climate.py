"""Klimakrise: Seite /lage/klima.

Anders als die anderen Krisen ist die Klimakrise kein Land. Die Seite zeigt deshalb globale Messreihen
(Temperatur, CO2, arktisches Meereis) und wetterbedingte Katastrophen weltweit. Sie steht nicht in
app/conflicts.py, damit die laenderbezogenen Collectors (HDX HAPI, ACLED, ReliefWeb-Berichte) sie nicht
anfassen; Navigation, Startseite, Sitemap und Einordnung nehmen sie ueber dieses Modul auf.

Abschalten: CLIMATE_ENABLED=false.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.collectors.climate_collector import (CATEGORY_ORDER, CODE, IND_CO2, IND_DISPLACED, IND_ERA5, IND_SEAICE,
                                              IND_TEMP_MONTH, IND_TEMP_YEAR)
from app.config import get_settings

SLUG = "klima"
ACTIVE = ("alert", "current", "ongoing")   # ReliefWeb-Status einer noch laufenden Katastrophe
BASELINE = "1951–1980"           # NASA GISTEMP
BASELINE_PI = "1850–1900"        # vorindustriell (Copernicus, Bezug des 1,5-Grad-Ziels)
BASELINE_COMMON = "1991–2020"    # gemeinsamer Bezug fuer den Vergleich beider Quellen


@dataclass(frozen=True)
class ClimateMeta:
    """Gleiche Schnittstelle wie Conflict, soweit Navigation, Startseite und Feed sie brauchen."""
    code: str = CODE
    slug: str = SLUG
    label: str = "Klima"
    label_en: str = "Climate"
    title: str = "Klimakrise"
    title_en: str = "Climate crisis"
    description: str = ("Wie sich die Erde erwärmt, wie viel CO₂ in der Luft ist, wie das arktische Meereis "
                        "schrumpft und wo Fluten, Dürren, Stürme, Hitze und Waldbrände Menschen treffen.")
    description_en: str = ("How the planet is warming, how much CO₂ is in the air, how Arctic sea ice is "
                           "shrinking and where floods, droughts, storms, heat and wildfires hit people.")
    map_center: tuple = (20.0, 10.0)
    map_zoom: int = 2

    def text(self, name: str, lang: str = "de") -> str:
        if lang == "en":
            return getattr(self, f"{name}_en", "") or getattr(self, name)
        return getattr(self, name)


META = ClimateMeta()


def enabled() -> bool:
    return bool(get_settings().climate_enabled)


def _rows(db: Session, dataset: str, indicator: Optional[str] = None) -> list:
    from app.models import HumanitarianIndicator as H
    stmt = select(H.admin1, H.value, H.period_start, H.source).where(
        H.conflict == CODE, H.dataset == dataset, H.value.is_not(None), H.period_start.is_not(None))
    if indicator:
        stmt = stmt.where(H.indicator == indicator)
    return sorted(db.execute(stmt).all(), key=lambda r: r.period_start)


def _today() -> date:
    return datetime.now(timezone.utc).date()


# ── Messreihen ─────────────────────────────────────────────────────────────────────────────────

def temperature(db: Session) -> dict:
    """Jahresmittel seit 1880, juengster Monat und Mittel des laufenden Jahres bisher."""
    years = [{"x": r.period_start, "value": round(r.value, 2)} for r in _rows(db, "temperature", IND_TEMP_YEAR)]
    months = [{"x": r.period_start, "value": r.value} for r in _rows(db, "temperature", IND_TEMP_MONTH)]
    out = {"years": years, "latest_month": months[-1] if months else None, "ytd": None, "warmest": None}
    if months:
        last = months[-1]["x"]
        cur = [m["value"] for m in months if m["x"].year == last.year]
        if years and years[-1]["x"].year == last.year:
            cur = []            # Jahr ist schon vollstaendig
        if cur:
            out["ytd"] = {"year": last.year, "months": len(cur), "value": round(sum(cur) / len(cur), 2)}
    if years:
        w = max(years, key=lambda p: p["value"])
        out["warmest"] = {"year": w["x"].year, "value": w["value"]}
        out["last_year"] = years[-1]
        recent = [p["value"] for p in years[-10:]]
        early = [p["value"] for p in years if 1880 <= p["x"].year <= 1909]
        out["decade"] = round(sum(recent) / len(recent), 2)
        out["early"] = round(sum(early) / len(early), 2) if early else None
    return out


def era5(db: Session) -> dict:
    """Copernicus ERA5: Jahresmittel gegenueber 1850-1900 seit 1940, laufendes Jahr bisher, juengster Tag."""
    years = [{"x": r.period_start, "value": round(r.value, 2)} for r in _rows(db, "temperature-era5",
                                                                              IND_ERA5[("year", "pi")])]
    days = _rows(db, "temperature-era5", IND_ERA5[("day", "pi")])
    out = {"years": years, "ytd": None, "latest_day": None, "above_15": [], "warmest": None, "last_year": None}
    if days:
        last = days[-1]
        out["latest_day"] = {"x": last.period_start, "value": round(last.value, 2)}
        cur = [r.value for r in days if r.period_start.year == last.period_start.year]
        complete = years and years[-1]["x"].year == last.period_start.year
        if cur and not complete:
            out["ytd"] = {"year": last.period_start.year, "days": len(cur), "until": last.period_start,
                          "value": round(sum(cur) / len(cur), 2)}
    if years:
        out["last_year"] = years[-1]
        out["above_15"] = [p["x"].year for p in years if p["value"] > 1.5]
        w = max(years, key=lambda p: p["value"])
        out["warmest"] = {"year": w["x"].year, "value": w["value"]}
    return out


def compare(db: Session, n: int = 10) -> dict:
    """NASA und Copernicus auf denselben Bezug (1991-2020) gebracht: NASA-Werte minus ihr eigenes Mittel
    1991-2020. So zeigt sich, ob beide Quellen dasselbe sagen; die Bezugszeitraeume der Anbieter selbst
    sind nicht vergleichbar."""
    nasa = {r.period_start.year: r.value for r in _rows(db, "temperature", IND_TEMP_YEAR)}
    ref = [nasa[y] for y in range(1991, 2021) if y in nasa]
    era = {r.period_start.year: r.value for r in _rows(db, "temperature-era5", IND_ERA5[("year", "91")])}
    if len(ref) < 30 or not era:
        return {"rows": [], "max_diff": None}
    shift = sum(ref) / len(ref)
    years = sorted(set(nasa) & set(era))[-n:]
    rows = [{"year": y, "nasa": round(nasa[y] - shift, 2), "era5": round(era[y], 2),
             "diff": round(era[y] - (nasa[y] - shift), 2)} for y in years]
    return {"rows": rows, "max_diff": max((abs(r["diff"]) for r in rows), default=None)}


def co2(db: Session) -> dict:
    """Jahresmittel (nur volle Jahre) und juengster Monat; Vergleich mit demselben Monat ein Jahr vorher."""
    rows = _rows(db, "co2", IND_CO2)
    if not rows:
        return {"years": [], "latest": None}
    by_year = defaultdict(list)
    for r in rows:
        by_year[r.period_start.year].append(r.value)
    years = [{"x": date(y, 1, 1), "value": round(sum(v) / len(v), 2)} for y, v in sorted(by_year.items())
             if len(v) == 12]
    last = rows[-1]
    prev = next((r for r in rows if r.period_start == date(last.period_start.year - 1, last.period_start.month, 1)),
                None)
    first = years[0] if years else None
    return {"years": years, "first": first,
            "latest": {"x": last.period_start, "value": round(last.value, 2),
                       "delta": round(last.value - prev.value, 2) if prev else None}}


def sea_ice(db: Session) -> dict:
    rows = _rows(db, "sea-ice", IND_SEAICE)
    years = [{"x": r.period_start, "value": round(r.value, 2)} for r in rows]
    if not years:
        return {"years": [], "latest": None}
    first = years[0]
    low = min(years, key=lambda p: p["value"])
    return {"years": years, "latest": years[-1], "first": first, "lowest": {"year": low["x"].year, "value": low["value"]},
            "loss_pct": round(100 * (1 - years[-1]["value"] / first["value"])) if first["value"] else None}


# ── Katastrophen ───────────────────────────────────────────────────────────────────────────────

def _disaster_rows(db: Session, days: int) -> list:
    from app.models import Disaster
    since = _today() - timedelta(days=days)
    return list(db.scalars(select(Disaster).where(Disaster.event_date >= since)
                           .order_by(Disaster.event_date.desc(), Disaster.name)))


def disasters(db: Session, days: int = 365, limit: int = 40, lang: str = "de") -> dict:
    from app.i18n import text
    rows = _disaster_rows(db, days)
    by_cat = Counter(d.category for d in rows)
    countries = Counter(d.country for d in rows if d.country)
    return {
        "items": [{"name": d.name, "category": d.category, "country": d.country, "date": d.event_date,
                   "status": d.status, "url": d.url} for d in rows[:limit]],
        "total": len(rows), "days": days,
        "by_category": [{"key": c, "label": str(text(f"dis.{c}", lang)), "value": by_cat[c]}
                        for c in CATEGORY_ORDER if by_cat.get(c)],
        "countries": [{"label": c, "value": n} for c, n in countries.most_common(10)],
        "n_countries": len(countries),
        "ongoing": sum(1 for d in rows if d.status in ACTIVE),
    }


def disaster_points(db: Session, days: int = 365) -> list:
    pts = []
    for d in _disaster_rows(db, days):
        if d.latitude is None or d.longitude is None:
            continue
        pts.append({"lat": d.latitude, "lon": d.longitude, "name": d.name, "category": d.category,
                    "country": d.country, "date": d.event_date.isoformat(), "url": d.url,
                    "ongoing": d.status in ACTIVE})
    return pts


def displacement(db: Session, months: int = 6, limit: int = 10) -> dict:
    """IDMC: Vertreibungen durch wetterbedingte Katastrophen je Land, juengste `months` Monate mit Daten."""
    rows = _rows(db, "disaster-displacement", IND_DISPLACED)
    if not rows:
        return {"items": [], "total": 0}
    last = max(r.period_start for r in rows)
    y, m = divmod(last.month - months, 12)
    since = date(last.year + y, m + 1, 1)
    acc = Counter()
    for r in rows:
        if r.period_start >= since:
            acc[r.admin1] += r.value
    return {"items": [{"label": c, "value": v} for c, v in acc.most_common(limit)], "total": sum(acc.values()),
            "since": since, "until": last}


# ── Zusammenstellung ───────────────────────────────────────────────────────────────────────────

def tiles(temp: dict, c: dict, ice: dict, dis: dict, disp: dict, e5: Optional[dict] = None) -> list:
    out = []
    e5 = e5 or {}
    if e5.get("ytd"):
        out.append({"key": "climate.tile_copernicus_ytd", "value": e5["ytd"]["value"], "deg": True, "era5": True,
                    "as_of": e5["ytd"]["until"], "source": "Copernicus ERA5",
                    "note": ("climate.vs_base", BASELINE_PI)})
    elif e5.get("last_year"):
        out.append({"key": "climate.tile_copernicus_year", "value": e5["last_year"]["value"], "deg": True, "era5": True,
                    "as_of": e5["last_year"]["x"], "year": True, "source": "Copernicus ERA5",
                    "note": ("climate.vs_base", BASELINE_PI)})
    if temp.get("ytd"):
        out.append({"key": "climate.tile_ytd", "value": temp["ytd"]["value"], "deg": True,
                    "as_of": temp["latest_month"]["x"], "month": True, "source": "NASA GISTEMP",
                    "note": ("climate.vs_base", BASELINE)})
    elif temp.get("last_year"):
        out.append({"key": "climate.tile_year", "value": temp["last_year"]["value"], "deg": True,
                    "as_of": temp["last_year"]["x"], "year": True, "source": "NASA GISTEMP",
                    "note": ("climate.vs_base", BASELINE)})
    if c.get("latest"):
        d = c["latest"]["delta"]
        out.append({"key": "climate.tile_co2", "value": c["latest"]["value"], "ppm": True,
                    "as_of": c["latest"]["x"], "month": True, "source": "NOAA GML",
                    "note": ("climate.co2_delta", round(d, 1)) if d and d > 0 else None})
    if ice.get("latest"):
        out.append({"key": "climate.tile_ice", "value": ice["latest"]["value"], "mkm2": True,
                    "as_of": ice["latest"]["x"], "year": True, "source": "NSIDC"})
    if dis.get("total"):
        out.append({"key": "climate.tile_disasters", "value": dis["total"], "as_of": _today(),
                    "source": "ReliefWeb"})
    if disp.get("total"):
        out.append({"key": "climate.tile_displaced", "value": disp["total"], "as_of": disp["until"], "month": True,
                    "source": "IDMC"})
    return out


def freshness(db: Session) -> Optional[datetime]:
    from app.models import Disaster, HumanitarianIndicator as H
    a = db.scalar(select(func.max(H.collected_at)).where(H.conflict == CODE))
    b = db.scalar(select(func.max(Disaster.collected_at)))
    vals = [v for v in (a, b) if v]
    return max(vals) if vals else None


def page(db: Session, lang: str) -> dict:
    from app import data
    temp, c, ice, e5 = temperature(db), co2(db), sea_ice(db), era5(db)
    dis, disp = disasters(db, lang=lang), displacement(db)
    return {"conflict": META, "temperature": temp, "era5": e5, "compare": compare(db), "co2": c, "sea_ice": ice,
            "disasters": dis, "displacement": disp, "tiles": tiles(temp, c, ice, dis, disp, e5),
            "briefs": data.briefs(db, CODE, lang), "fetched": freshness(db), "baseline": BASELINE,
            "baseline_pi": BASELINE_PI, "baseline_common": BASELINE_COMMON, "has_points": bool(dis["total"])}


def card(db: Session, lang: str) -> dict:
    """Startseite: Kacheln und die Temperaturkurve der letzten Jahrzehnte."""
    from app import data
    temp, c, ice, e5 = temperature(db), co2(db), sea_ice(db), era5(db)
    dis, disp = disasters(db), displacement(db)
    b = data.briefs(db, CODE, lang, limit=1)
    t = tiles(temp, c, ice, dis, disp, e5)
    if any(x.get("era5") for x in t):          # auf der Startseite nur eine Temperatur-Kachel
        t = [x for x in t if x["source"] != "NASA GISTEMP"]
    return {"conflict": META, "climate": True, "tiles": t[:4],
            "temperature": temp["years"][-75:], "brief": b[0] if b else None}


def facts(db: Session) -> dict:
    """Zahlen fuer die woechentliche Einordnung (app/pipeline/brief.py)."""
    temp, c, ice = temperature(db), co2(db), sea_ice(db)
    dis, disp = disasters(db, days=30, limit=15), displacement(db, months=3)
    f: dict = {"thema": "Klimakrise (global)", "heute": _today().isoformat()}
    e5 = era5(db)
    if e5["years"]:
        f["temperatur_copernicus"] = {
            "quelle": "Copernicus ERA5 (C3S/ECMWF)", "einheit": f"°C Abweichung vom vorindustriellen Mittel {BASELINE_PI}",
            "letzte_jahre": [{"jahr": p["x"].year, "abweichung": p["value"]} for p in e5["years"][-5:]],
            "jahre_ueber_1_5_grad": e5["above_15"], "laufendes_jahr_bisher": e5["ytd"] and {
                "jahr": e5["ytd"]["year"], "bis": e5["ytd"]["until"].isoformat(), "abweichung": e5["ytd"]["value"]},
            "juengster_tag": e5["latest_day"] and {"datum": e5["latest_day"]["x"].isoformat(),
                                                   "abweichung": e5["latest_day"]["value"]},
            "hinweis": "Ein einzelnes Jahr über 1,5 °C bedeutet nicht, dass das 1,5-Grad-Ziel des Pariser "
                       "Abkommens verfehlt ist; es bezieht sich auf das Mittel über rund 20 Jahre."}
    if temp["years"]:
        f["temperatur"] = {
            "quelle": "NASA GISTEMP v4", "einheit": f"°C Abweichung vom Mittel {BASELINE}",
            "letzte_jahre": [{"jahr": p["x"].year, "abweichung": p["value"]} for p in temp["years"][-5:]],
            "waermstes_jahr": temp.get("warmest"),
            "juengster_monat": ({"monat": temp["latest_month"]["x"].strftime("%Y-%m"),
                                 "abweichung": round(temp["latest_month"]["value"], 2)} if temp["latest_month"] else None),
            "laufendes_jahr_bisher": temp.get("ytd")}
    if c.get("latest"):
        f["co2"] = {"quelle": "NOAA GML, Mauna Loa", "einheit": "ppm",
                    "juengster_monat": c["latest"]["x"].strftime("%Y-%m"), "wert": c["latest"]["value"],
                    "veraenderung_zum_vorjahresmonat": c["latest"]["delta"]}
    if ice.get("latest"):
        f["meereis_arktis_september"] = {"quelle": "NSIDC Sea Ice Index", "einheit": "Mio. km²",
                                         "jahr": ice["latest"]["x"].year, "wert": ice["latest"]["value"],
                                         "erstes_jahr": ice["first"]["x"].year, "wert_erstes_jahr": ice["first"]["value"],
                                         "niedrigster_wert": ice["lowest"]}
    if dis["total"]:
        f["katastrophen_letzte_30_tage"] = {
            "quelle": "ReliefWeb (nur wetter- und klimabedingte Katastrophenarten)", "anzahl": dis["total"],
            "nach_art": {x["key"]: x["value"] for x in dis["by_category"]},
            "beispiele": [{"name": d["name"], "land": d["country"], "datum": d["date"].isoformat()}
                          for d in dis["items"][:8]],
            "hinweis": "Nicht jede einzelne Katastrophe ist dem Klimawandel zuzuschreiben."}
    if disp.get("total"):
        f["vertreibungen_durch_katastrophen"] = {"quelle": "IDMC", "von": disp["since"].isoformat(),
                                                 "bis": disp["until"].isoformat(), "gesamt": round(disp["total"]),
                                                 "laender": disp["items"][:5]}
    return f


def export_rows(db: Session) -> list:
    from app.models import HumanitarianIndicator as H
    return list(db.scalars(select(H).where(H.conflict == CODE).order_by(H.dataset, H.indicator, H.admin1,
                                                                         H.period_start)))
