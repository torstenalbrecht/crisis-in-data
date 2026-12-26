"""Orte: Suche und Ortsseiten fuer Laender, Gebiete (admin1) und Kreise (admin2).

Die Liste der Orte entsteht aus den Daten selbst: Jedes Land, Gebiet und jeder Kreis, zu dem HDX HAPI Zahlen
geliefert hat, ist ein Ort. So fuehrt die Suche nie auf eine leere Seite, und die Namen sind genau die der
Quellen (meist Englisch). Gebiete kommen aus Gewalt, Ernaehrungslage, Vertreibung und Bedarf; Kreise aus den
Kreiswerten der Gewalt (letzte 13 Monate).

URLs:  /ort/<iso3>                    Land (bei einer Krise: Weiterleitung auf /lage/<slug>)
       /ort/<iso3>/<gebiet>            Gebiet
       /ort/<iso3>/<gebiet>/<kreis>    Kreis
"""
from __future__ import annotations

import json
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import conflicts

REFDATA = Path(__file__).resolve().parent / "refdata"
# Datensaetze, deren admin1-Spalte ein Gebiet ist (bei funding steht dort der Name des Aufrufs)
AREA_DATASETS = ("conflict-events", "food-security", "idps", "humanitarian-needs")
COUNTRY_DATASETS = AREA_DATASETS + ("refugees", "funding")
ADM2 = "conflict-events-adm2"
INDEX_TTL = 600          # Sekunden


@lru_cache(maxsize=1)
def _names() -> dict:
    p = REFDATA / "countries.json"
    return json.loads(p.read_text()) if p.exists() else {}


def country_name(iso3: str, lang: str = "de") -> str:
    n = _names().get(iso3.upper())
    return (n[1] if lang == "en" else n[0]) if n else iso3.upper()


def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "x"


def fold(text: str) -> str:
    """Fuer die Suche: ohne Akzente, klein, nur Buchstaben/Ziffern mit einfachen Leerzeichen."""
    s = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def crisis_for_iso3(iso3: str):
    for c in conflicts.enabled_codes():
        cf = conflicts.get(c)
        if cf.iso3 == iso3.upper():
            return cf
    return None


def code_for_iso3(iso3: str) -> str:
    c = crisis_for_iso3(iso3)
    return c.code if c else iso3.upper()


@dataclass(frozen=True)
class Place:
    iso3: str
    code: str                  # Schluessel in humanitarian_indicators (Krisen-Code oder ISO3)
    admin1: str = ""
    admin2: str = ""

    @property
    def level(self) -> int:
        return 2 if self.admin2 else (1 if self.admin1 else 0)

    @property
    def key(self) -> str:
        return "/".join(x for x in (self.iso3, self.admin1, self.admin2) if x)

    @property
    def path(self) -> str:
        parts = ["/ort", self.iso3.lower()] + [slugify(x) for x in (self.admin1, self.admin2) if x]
        return "/".join(parts)

    def name(self, lang: str = "de") -> str:
        return self.admin2 or self.admin1 or country_name(self.iso3, lang)

    def full_name(self, lang: str = "de") -> str:
        return ", ".join(x for x in (self.admin2, self.admin1, country_name(self.iso3, lang)) if x)

    @property
    def crisis(self):
        return crisis_for_iso3(self.iso3)


@dataclass
class _Index:
    built: float = 0.0
    places: list = field(default_factory=list)
    by_path: dict = field(default_factory=dict)


_INDEX = _Index()


def _code_iso3() -> dict:
    out = {}
    for c in conflicts.enabled_codes():
        out[c] = conflicts.get(c).iso3
    return out


def build_index(db: Session) -> list:
    from app.models import HumanitarianIndicator as H
    crisis_iso = _code_iso3()
    known = set(_names())

    def iso_of(code: str) -> Optional[str]:
        if code in crisis_iso:
            return crisis_iso[code]
        return code if code in known else None

    places: dict = {}
    for code, in db.execute(select(H.conflict).where(H.dataset.in_(COUNTRY_DATASETS)).distinct()).all():
        iso = iso_of(code)
        if iso:
            places[(iso, "", "")] = Place(iso, code)
    for code, adm in db.execute(select(H.conflict, H.admin1).where(
            H.dataset.in_(AREA_DATASETS), H.admin1 != "").distinct()).all():
        iso = iso_of(code)
        if iso and adm:
            places.setdefault((iso, adm, ""), Place(iso, code, adm))
    for code, adm in db.execute(select(H.conflict, H.admin1).where(H.dataset == ADM2).distinct()).all():
        iso = iso_of(code)
        a1, _, a2 = (adm or "").partition("|")
        if iso and a1 and a2:
            places.setdefault((iso, a1, ""), Place(iso, code, a1))
            places.setdefault((iso, a1, a2), Place(iso, code, a1, a2))
    return sorted(places.values(), key=lambda p: (p.level, country_name(p.iso3), p.admin1, p.admin2))


def index(db: Session, refresh: bool = False) -> list:
    if refresh or not _INDEX.places or time.time() - _INDEX.built > INDEX_TTL:
        places = build_index(db)
        _INDEX.places = places
        _INDEX.by_path = {p.path: p for p in places}
        _INDEX.built = time.time()
    return _INDEX.places


def resolve(db: Session, iso3: str, a1: Optional[str] = None, a2: Optional[str] = None) -> Optional[Place]:
    index(db)
    parts = ["/ort", (iso3 or "").lower()] + [slugify(x) for x in (a1, a2) if x]
    return _INDEX.by_path.get("/".join(parts))


def countries(db: Session, lang: str = "de") -> list:
    return sorted((p for p in index(db) if p.level == 0), key=lambda p: fold(country_name(p.iso3, lang)))


def children(db: Session, place: Place) -> list:
    return [p for p in index(db) if p.iso3 == place.iso3 and p.level == place.level + 1
            and (place.level == 0 or p.admin1 == place.admin1)]


def search(db: Session, q: str, lang: str = "de", limit: int = 15) -> list:
    """Treffer: zuerst Namen, die mit der Eingabe beginnen, dann solche, die sie enthalten; Laender vor Gebieten
    vor Kreisen. Laender auch unter ihrem deutschen und englischen Namen und ISO3-Code."""
    needle = fold(q)
    if len(needle) < 2:
        return []
    scored = []
    for p in index(db):
        if p.level == 0:
            names = [country_name(p.iso3, "de"), country_name(p.iso3, "en"), p.iso3]
        else:
            names = [p.name()]
        best = None
        for n in names:
            f = fold(n)
            if f == needle:
                best = 0
            elif f.startswith(needle) or any(w.startswith(needle) for w in f.split()):
                best = 1 if best is None else min(best, 1)
            elif needle in f:
                best = 2 if best is None else min(best, 2)
        if best is not None:
            scored.append((best, p.level, fold(p.name(lang)), p))
    scored.sort(key=lambda x: x[:3])
    return [s[3] for s in scored[:limit]]


# ── Daten einer Ortsseite ─────────────────────────────────────────────────────────────────────

def disasters(db: Session, iso3: str, days: int = 365, limit: int = 8) -> dict:
    """Wetterbedingte Katastrophen im Land (aus der Klima-Seite), falls geladen."""
    from app.models import Disaster
    since = datetime.now(timezone.utc).date() - timedelta(days=days)
    try:
        rows = list(db.scalars(select(Disaster).where(Disaster.iso3 == iso3.upper(), Disaster.event_date >= since)
                               .order_by(Disaster.event_date.desc())))
    except Exception:
        db.rollback()
        rows = []
    return {"items": [{"name": d.name, "category": d.category, "date": d.event_date, "url": d.url,
                       "status": d.status} for d in rows[:limit]], "total": len(rows)}


def page(db: Session, place: Place, lang: str) -> dict:
    from app import data
    code, a1 = place.code, place.admin1 or None
    if place.level == 2:
        violence = data.violence_monthly(db, code, months=13, admin1=f"{place.admin1}|{place.admin2}",
                                         dataset=ADM2)
        regions = {"items": [], "since": None, "until": None}
        food, disp = None, {"series": [], "latest": None, "source": ""}
        need = {"total": None, "sectors": [], "as_of": None, "source": ""}
    else:
        violence = data.violence_monthly(db, code, admin1=a1)
        regions = data.violence_regions(db, code, admin1=a1)
        food, disp, need = data.ipc(db, code, admin1=a1), data.idps(db, code, admin1=a1), data.needs(db, code, admin1=a1)
    country = place.level == 0
    fund = data.funding(db, code) if country else []
    refs = data.refugees(db, code) if country else {"items": [], "total": None, "as_of": None, "series": [],
                                                   "source": ""}
    d = {"place": place, "violence": violence, "regions": regions, "food": food, "displacement": disp,
         "needs": need, "funding": fund, "refugees": refs,
         "disasters": disasters(db, place.iso3) if country else {"items": [], "total": 0},
         "children": children(db, place), "parent": parent(db, place)}
    d["tiles"] = data.headline(db, code, violence, None, food, disp, need, fund)
    d["has_data"] = bool(violence or food or disp["series"] or need["total"] or fund or refs["items"])
    return d


def parent(db: Session, place: Place) -> Optional[Place]:
    if place.level == 0:
        return None
    return resolve(db, place.iso3, place.admin1 if place.level == 2 else None)


ACLED_PARTS = ("violence", "violence_by_area")
SOURCE_URLS = {
    "hapi": "https://data.humdata.org/hapi",
    "acled": "https://acleddata.com/",
    "reliefweb": "https://reliefweb.int/",
}


def _iso(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v


def factsheet(place: Place, d: dict) -> dict:
    """Faktenblatt eines Ortes: alle Zahlen der Ortsseite, maschinenlesbar, mit Quelle und Zeitraum.

    Schluessel auf Englisch (stabil fuer Programme). Grundlage fuer API, Downloads und den Bericht.
    "indicators" enthaelt nur, wozu es Zahlen gibt.
    """
    ind: dict = {}
    v = d["violence"]
    if v:
        ind["violence"] = {
            "source": "ACLED via HDX HAPI", "source_url": SOURCE_URLS["acled"],
            "definition": "political violence (battles, explosions/remote violence, violence against civilians); "
                          "civilian targeting is a subset",
            "note": "The latest month may be incomplete.",
            "monthly": [{"month": p["x"].strftime("%Y-%m"), "events": p["events"], "fatalities": p["fatalities"],
                         "civilian_targeting_fatalities": p["civ_fatalities"]} for p in v[-12:]]}
    reg = d["regions"]
    if reg["items"]:
        ind["violence_by_area"] = {
            "source": "ACLED via HDX HAPI", "source_url": SOURCE_URLS["acled"],
            "period": [_iso(reg["since"]), _iso(reg["until"])],
            "unit": "districts" if place.level == 1 else "areas",
            "items": [{"name": r["label"], "fatalities": r["fatalities"], "events": r["events"],
                       "civilian_targeting_fatalities": r["civ_fatalities"]} for r in reg["items"]]}
    food = d["food"]
    if food:
        cur = food["current"]
        ind["food_security"] = {
            "source": cur["source"], "source_url": SOURCE_URLS["hapi"],
            "period": [_iso(cur["period_start"]), _iso(cur["period_end"])],
            "population_analysed": int(cur["analysed"]), "phase3_plus": int(cur["p3plus"]), "phase5": int(cur["p5"]),
            "phases": {k: int(x) for k, x in cur["phases"].items()}}
        if food.get("projection"):
            pr = food["projection"]
            ind["food_security"]["projection"] = {"period": [_iso(pr["period_start"]), _iso(pr["period_end"])],
                                                  "phase3_plus": int(pr["p3plus"]), "phase5": int(pr["p5"])}
    disp = d["displacement"]
    if disp.get("latest"):
        ind["internally_displaced"] = {"source": disp["source"], "source_url": SOURCE_URLS["hapi"],
                                       "as_of": _iso(disp["latest"]["x"]), "people": disp["latest"]["value"]}
    need = d["needs"]
    if need.get("total"):
        ind["people_in_need"] = {"source": need["source"], "source_url": SOURCE_URLS["hapi"],
                                 "year": need["as_of"].year, "people": need["total"],
                                 "sectors": [{"name": x["label"], "people": x["value"]} for x in need["sectors"]]}
    if d["funding"]:
        ind["appeal_funding"] = {"source": "OCHA FTS via HDX HAPI", "source_url": SOURCE_URLS["hapi"],
                                 "years": [{"year": x["year"], "required_usd": round(x["required"]),
                                            "funded_usd": round(x["funded"]), "funded_pct": x["pct"]}
                                           for x in d["funding"]]}
    refs = d["refugees"]
    if refs.get("total"):
        ind["refugees_abroad"] = {"source": refs["source"], "source_url": SOURCE_URLS["hapi"],
                                  "year": refs["as_of"].year, "people": refs["total"],
                                  "by_country_of_asylum": [{"name": x["label"], "people": x["value"]}
                                                           for x in refs["items"]]}
    if d["disasters"]["total"]:
        ind["weather_disasters"] = {
            "source": "ReliefWeb (UN OCHA)", "source_url": SOURCE_URLS["reliefweb"], "period_days": 365,
            "note": "Weather-related types only; not every single disaster is attributable to climate change.",
            "count": d["disasters"]["total"],
            "items": [{"name": x["name"], "type": x["category"], "date": _iso(x["date"]), "url": x["url"]}
                      for x in d["disasters"]["items"]]}
    return {"place": {"key": place.key, "level": ("country", "area", "district")[place.level], "iso3": place.iso3,
                      "country": country_name(place.iso3, "en"), "country_de": country_name(place.iso3, "de"),
                      "area": place.admin1 or None, "district": place.admin2 or None, "path": place.path},
            "indicators": ind}


def without_acled(sheet: dict) -> dict:
    """Fuer API und Downloads: ACLED-Zahlen nur mit Erlaubnis weitergeben (API_INCLUDE_ACLED)."""
    out = dict(sheet, indicators={k: v for k, v in sheet["indicators"].items() if k not in ACLED_PARTS})
    if any(k in sheet["indicators"] for k in ACLED_PARTS):
        out["omitted"] = {"violence": "ACLED figures are shown on the website but not redistributed here. "
                                      "Get them from HDX (https://data.humdata.org/hapi) or ACLED "
                                      "(https://acleddata.com/)."}
    return out


def satellite_link(place: "Place", lang: str = "de") -> str:
    """Link auf Bildzeuge, zentriert auf den Ort: Kreis/Gebiet aus geoBoundaries, Land aus country_points.

    Leer, wenn kein Punkt bekannt ist. Zoom: Kreis 13, Gebiet 11, Land 10 (dort zeigt die Seite Sentinel-2)."""
    from urllib.parse import quote
    from app import admin_points
    from app.collectors.climate_collector import country_point
    lat = lon = None
    if place.level:
        hit = admin_points.locate(place.iso3, place.admin1, place.admin2)
        if hit:
            lat, lon = hit[0], hit[1]
            zoom = 13 if hit[3] == 2 else 11
    if lat is None:
        lat, lon = country_point(place.iso3)
        zoom = 10
    if lat is None:
        return ""
    name = place.name(lang) if place.level == 0 else f"{place.name(lang)}, {country_name(place.iso3, lang)}"
    return f"/bildzeuge#@{lat:.5f},{lon:.5f},{zoom},,,swipe,{quote(name, safe='')}"

