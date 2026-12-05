"""Klimakrise: globale Messreihen und wetterbedingte Katastrophen, alles ohne Konto.

  NASA GISTEMP v4      globale Temperaturabweichung je Monat und Jahr (gegenueber 1951-1980)
  Copernicus ERA5      globale Lufttemperatur je Tag (Climate Pulse, C3S/ECMWF), gegenueber 1991-2020 und
                       umgerechnet auf die vorindustrielle Zeit 1850-1900; gespeichert als Jahres-, Monats- und
                       (fuer die letzten zwei Jahre) Tageswerte
  NOAA GML             CO2-Konzentration am Mauna Loa je Monat (ppm)
  NSIDC Sea Ice Index  Ausdehnung des arktischen Meereises im September (Jahresminimum)
  ReliefWeb            Fluten, Duerren, Stuerme, Hitzewellen, Waldbraende, Kaeltewellen weltweit; Status
                       alert | current | past
                       (braucht dieselbe freigegebene RELIEFWEB_APPNAME wie die Berichte)
  IDMC (optional)      Vertreibungen durch Katastrophen der letzten 180 Tage je Land und Monat; nur mit
                       IDMC_CLIENT_ID (kostenlos: https://www.internal-displacement.org/database/api-documentation/)

Die Messreihen landen in humanitarian_indicators mit conflict = "KLIMA" (Datensaetze temperature, co2,
sea-ice, disaster-displacement), die Katastrophen in der Tabelle disasters. Jeder Teil laeuft fuer sich:
faellt eine Quelle aus, laufen die anderen weiter.

    python -m app.collectors.climate_collector
"""
from __future__ import annotations

import csv
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Optional

import httpx
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.upsert import upsert

logger = logging.getLogger(__name__)

CODE = "KLIMA"
GISTEMP_URL = "https://data.giss.nasa.gov/gistemp/tabledata_v4/GLB.Ts+dSST.csv"
ERA5_URL = "https://sites.ecmwf.int/data/climatepulse/data/series/era5_daily_series_2t_global.csv"
# C3S: das Mittel 1991-2020 liegt 0,88 °C ueber dem vorindustriellen Mittel 1850-1900 (so rechnet Copernicus
# in seinen Klimaberichten um). Steht in der Datei ein anderer Wert, gilt der.
ERA5_PREINDUSTRIAL_OFFSET = 0.88
ERA5_DAYS = 730
CO2_URL = "https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_mm_mlo.csv"
# NSIDC hat den Sea Ice Index 2025 auf Version 4 umgestellt; die alte Datei bleibt als Rueckfall
SEAICE_URLS = ("https://noaadata.apps.nsidc.org/NOAA/G02135/north/monthly/data/N_09_extent_v4.0.csv",
               "https://noaadata.apps.nsidc.org/NOAA/G02135/north/monthly/data/N_09_extent_v3.0.csv")
RELIEFWEB_URL = "https://api.reliefweb.int/v2/disasters"
IDMC_URL = "https://helix-tools-api.idmc.org/external-api/idus/last-180-days/"

UPDATE_COLS = ("value", "unit", "period_end", "source", "source_url", "collected_at")
INDEX = ["conflict", "dataset", "indicator", "admin1", "period_start"]

IND_TEMP_MONTH = "Globale Temperaturabweichung (Monat)"
IND_TEMP_YEAR = "Globale Temperaturabweichung (Jahr)"
IND_ERA5 = {("year", "pi"): "ERA5 Temperaturabweichung gegenueber 1850-1900 (Jahr)",
            ("month", "pi"): "ERA5 Temperaturabweichung gegenueber 1850-1900 (Monat)",
            ("day", "pi"): "ERA5 Temperaturabweichung gegenueber 1850-1900 (Tag)",
            ("year", "91"): "ERA5 Temperaturabweichung gegenueber 1991-2020 (Jahr)",
            ("month", "91"): "ERA5 Temperaturabweichung gegenueber 1991-2020 (Monat)",
            ("day", "91"): "ERA5 Temperaturabweichung gegenueber 1991-2020 (Tag)"}
IND_CO2 = "CO2 Mauna Loa (Monatsmittel)"
IND_SEAICE = "Arktisches Meereis im September"
IND_DISPLACED = "Vertreibungen durch Katastrophen"

# ReliefWeb-Katastrophenarten, die wetter- bzw. klimabedingt sind, und ihre Gruppe auf der Seite.
# Bewusst nicht dabei: Erdbeben, Tsunamis, Vulkane, Epidemien, Erdrutsche (oft, aber nicht immer Regen).
CATEGORIES = {
    "Flood": "flood", "Flash Flood": "flood", "Storm Surge": "flood",
    "Tropical Cyclone": "storm", "Extratropical Cyclone": "storm", "Severe Local Storm": "storm",
    "Drought": "drought",
    "Heat Wave": "heat",
    "Wild Fire": "fire",
    "Cold Wave": "cold",
}
CATEGORY_ORDER = ("flood", "storm", "drought", "heat", "fire", "cold")
RW_FIELDS = ["name", "glide", "status", "date.event", "date.created", "primary_type.name", "type.name",
             "primary_country.name", "primary_country.iso3", "country.name", "url_alias", "url"]
# ReliefWeb fuehrt zu Katastrophen keine Koordinaten; der Punkt auf der Karte ist der Mittelpunkt des Landes
# (app/refdata/country_points.json, erzeugt mit scripts/build_country_points.py)
_POINTS: Optional[dict] = None


def country_point(iso3: Optional[str]) -> tuple:
    global _POINTS
    if _POINTS is None:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parent.parent / "refdata" / "country_points.json"
        _POINTS = json.loads(p.read_text()) if p.exists() else {}
    hit = _POINTS.get((iso3 or "").upper())
    return (hit[0], hit[1]) if hit else (None, None)


def _num(v) -> Optional[float]:
    try:
        f = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return f


def _row(dataset: str, indicator: str, start: date, end: Optional[date], value: float, unit: str,
         source: str, url: str, admin1: str = "") -> dict:
    return {"conflict": CODE, "dataset": dataset, "indicator": indicator, "admin1": admin1[:256],
            "value": value, "unit": unit, "period_start": start, "period_end": end, "source": source,
            "source_url": url, "collected_at": datetime.now(timezone.utc)}


def _month_end(y: int, m: int) -> date:
    return (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))


# ── Parser (rein funktional, testbar) ──────────────────────────────────────────────────────────

def parse_gistemp(text: str) -> list:
    """GLB.Ts+dSST.csv: erste Zeile Titel, dann "Year,Jan,...,Dec,J-D,...". Fehlwerte als "***".
    Liefert Monatswerte und Jahresmittel (nur vollstaendige Jahre) in Grad Celsius."""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith("Year,")), None)
    if start is None:
        raise ValueError("GISTEMP: Kopfzeile nicht gefunden")
    reader = csv.DictReader(lines[start:])
    src, url = "NASA GISTEMP v4", "https://data.giss.nasa.gov/gistemp/"
    months = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
    out = []
    for r in reader:
        try:
            y = int(r["Year"])
        except (TypeError, ValueError, KeyError):
            continue
        for i, m in enumerate(months, start=1):
            v = _num(r.get(m))
            if v is not None:
                out.append(_row("temperature", IND_TEMP_MONTH, date(y, i, 1), _month_end(y, i), v, "°C", src, url))
        v = _num(r.get("J-D"))
        if v is not None:
            out.append(_row("temperature", IND_TEMP_YEAR, date(y, 1, 1), date(y, 12, 31), v, "°C", src, url))
    return out


def era5_offset(text: str) -> float:
    """Abstand 1991-2020 zu 1850-1900 aus den Kommentarzeilen der Datei, sonst der C3S-Standardwert."""
    import re
    for ln in text.splitlines():
        if ln.startswith("#") and "1850" in ln:
            m = re.search(r"([0-9]+[.,][0-9]+)\s*°?\s*C", ln)
            if m:
                v = float(m.group(1).replace(",", "."))
                if 0.5 < v < 1.5:
                    return v
    return ERA5_PREINDUSTRIAL_OFFSET


def parse_era5(text: str, today: Optional[date] = None) -> list:
    """Climate Pulse era5_daily_series_2t_global.csv: Kommentare mit #, dann date,2t,clim_91-20,ano_91-20,status.
    Liefert Jahresmittel (nur volle Jahre), Monatsmittel (der laufende Monat nur, wenn er vollstaendig ist,
    sonst als Mittel bis zum letzten Tag) und Tageswerte der letzten ERA5_DAYS Tage -- jeweils gegenueber
    1991-2020 und gegenueber 1850-1900."""
    offset = era5_offset(text)
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        raise ValueError("ERA5: keine Daten")
    reader = csv.reader(lines)
    head = [h.strip().lower() for h in next(reader)]
    try:
        i_ano = next(i for i, h in enumerate(head) if h.startswith("ano") and "91" in h)
    except StopIteration:
        raise ValueError(f"ERA5: keine Anomalie-Spalte in {head}")
    days = []
    for r in reader:
        try:
            d = date.fromisoformat(r[0].strip()[:10])
        except (ValueError, IndexError):
            continue
        v = _num(r[i_ano]) if len(r) > i_ano else None
        if v is not None:
            days.append((d, v))
    days.sort()
    if not days:
        return []
    src, url = "Copernicus ERA5 (C3S/ECMWF)", "https://pulse.climate.copernicus.eu/"
    last = days[-1][0]
    out = []

    def add(kind, start, end, v91):
        for base, v in (("91", v91), ("pi", v91 + offset)):
            out.append(_row("temperature-era5", IND_ERA5[(kind, base)], start, end, round(v, 3), "°C", src, url))

    by_year, by_month = defaultdict(list), defaultdict(list)
    for d, v in days:
        by_year[d.year].append(v)
        by_month[(d.year, d.month)].append(v)
    for y, vals in by_year.items():
        if date(y, 12, 31) <= last:
            add("year", date(y, 1, 1), date(y, 12, 31), sum(vals) / len(vals))
    for (y, m), vals in by_month.items():
        add("month", date(y, m, 1), min(_month_end(y, m), last), sum(vals) / len(vals))
    cutoff = (today or last) - timedelta(days=ERA5_DAYS)
    for d, v in days:
        if d > cutoff:
            add("day", d, d, v)
    return out


def parse_co2(text: str) -> list:
    """co2_mm_mlo.csv: Kommentarzeilen mit #, dann year,month,decimal date,average,deseasonalized,..."""
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    out = []
    for r in csv.DictReader(lines):
        try:
            y, m = int(r["year"]), int(r["month"])
        except (TypeError, ValueError, KeyError):
            continue
        v = _num(r.get("average"))
        if v is None or v < 0:          # -99.99 = fehlt
            continue
        out.append(_row("co2", IND_CO2, date(y, m, 1), _month_end(y, m), v, "ppm", "NOAA GML (Mauna Loa)",
                        "https://gml.noaa.gov/ccgg/trends/"))
    return out


def parse_seaice(text: str) -> list:
    """N_09_extent_v*.csv: year, mo, source_dataset/data-type, region, extent, area (Mio. km²); -9999 = fehlt."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    reader = csv.reader(lines)
    head = [h.strip().lower() for h in next(reader)]
    try:
        iy, ie = head.index("year"), head.index("extent")
    except ValueError:
        raise ValueError(f"Meereis: unbekannte Spalten {head}")
    out = []
    for r in reader:
        try:
            y = int(r[iy].strip())
        except (ValueError, IndexError):
            continue
        v = _num(r[ie]) if len(r) > ie else None
        if v is None or v < 0:
            continue
        out.append(_row("sea-ice", IND_SEAICE, date(y, 9, 1), date(y, 9, 30), v, "Mio. km²", "NSIDC Sea Ice Index",
                        "https://nsidc.org/data/g02135"))
    return out


def category_of(types: list) -> Optional[str]:
    """Gruppe einer Katastrophe: zuerst der Haupttyp, sonst der erste passende weitere Typ."""
    for t in types:
        if t in CATEGORIES:
            return CATEGORIES[t]
    return None


def parse_disaster(entry: dict) -> Optional[dict]:
    f = entry.get("fields") or {}
    primary = (f.get("primary_type") or {}).get("name")
    types = [t.get("name") for t in (f.get("type") or []) if isinstance(t, dict) and t.get("name")]
    ordered = ([primary] if primary else []) + [t for t in types if t != primary]
    cat = category_of(ordered)
    if not cat:
        return None
    when = (f.get("date") or {}).get("event") or (f.get("date") or {}).get("created")
    try:
        day = datetime.fromisoformat(str(when).replace("Z", "+00:00")).date()
    except ValueError:
        return None
    pc = f.get("primary_country") or {}
    iso3 = (pc.get("iso3") or "").upper()[:3] or None
    lat, lon = country_point(iso3)
    countries = [c.get("name") for c in (f.get("country") or []) if isinstance(c, dict) and c.get("name")]
    return {
        "id": str(entry.get("id") or f.get("id")), "name": (f.get("name") or "")[:512], "glide": f.get("glide"),
        "category": cat, "types": ", ".join(ordered)[:256], "status": f.get("status"), "event_date": day,
        "country": pc.get("name"), "iso3": iso3,
        "countries": ", ".join(countries)[:1024] or None,
        "latitude": lat, "longitude": lon,
        "url": f.get("url_alias") or f.get("url"), "collected_at": datetime.now(timezone.utc),
    }


def aggregate_idmc(items: list) -> list:
    """IDMC IDU: Vertreibungen durch wetterbedingte Katastrophen je Land und Monat (empfohlene Zahl)."""
    acc: dict = defaultdict(float)
    for it in items:
        if str(it.get("displacement_type") or "").lower() != "disaster":
            continue
        if it.get("role") and str(it["role"]).lower() != "recommended figure":
            continue
        cat = str(it.get("category") or "")
        if cat and "weather" not in cat.lower():
            continue
        n = _num(it.get("figure"))
        when = it.get("displacement_date") or it.get("displacement_start_date") or it.get("event_start_date")
        country = it.get("country") or it.get("iso3")
        if not n or not when or not country:
            continue
        try:
            d = date.fromisoformat(str(when)[:10])
        except ValueError:
            continue
        acc[(str(country), date(d.year, d.month, 1))] += n
    return [_row("disaster-displacement", IND_DISPLACED, m, _month_end(m.year, m.month), v, "Vertreibungen",
                 "IDMC (Internal Displacement Updates)", "https://www.internal-displacement.org/", admin1=c)
            for (c, m), v in sorted(acc.items())]


# ── Abruf ──────────────────────────────────────────────────────────────────────────────────────

class ClimateCollector:
    def __init__(self, client: Optional[httpx.Client] = None, settings=None):
        self.settings = settings or get_settings()
        self._client = client

    def _get(self, client: httpx.Client, url: str, **kw) -> httpx.Response:
        r = client.get(url, **kw)
        r.raise_for_status()
        return r

    def series(self, client: httpx.Client) -> list:
        rows = []
        for name, fn in (("Temperatur NASA", self._temperature), ("Temperatur ERA5", self._era5),
                         ("CO2", self._co2), ("Meereis", self._seaice)):
            try:
                part = fn(client)
                logger.info("Klima %s: %d Werte", name, len(part))
                rows += part
            except Exception:
                logger.exception("Klima %s: Abruf fehlgeschlagen", name)
        return rows

    def _temperature(self, client) -> list:
        return parse_gistemp(self._get(client, GISTEMP_URL).text)

    def _era5(self, client) -> list:
        return parse_era5(self._get(client, ERA5_URL).text)

    def _co2(self, client) -> list:
        return parse_co2(self._get(client, CO2_URL).text)

    def _seaice(self, client) -> list:
        last = None
        for url in SEAICE_URLS:
            try:
                return parse_seaice(self._get(client, url).text)
            except httpx.HTTPStatusError as e:
                last = e
        raise last

    def disasters(self, client: httpx.Client) -> list:
        appname = (self.settings.reliefweb_appname or "").strip()
        if not appname:
            logger.warning("RELIEFWEB_APPNAME fehlt -- Katastrophen werden uebersprungen.")
            return []
        since = datetime.now(timezone.utc) - timedelta(days=self.settings.climate_disaster_days)
        out, offset = [], 0
        while offset < 2000:
            body = {
                "filter": {"operator": "AND", "conditions": [
                    {"field": "type.name", "value": sorted(CATEGORIES), "operator": "OR"},
                    {"field": "date.event", "value": {"from": since.strftime("%Y-%m-%dT00:00:00+00:00")}},
                ]},
                "fields": {"include": RW_FIELDS},
                "sort": ["date.event:desc"],
                "limit": 500,
                "offset": offset,
            }
            r = client.post(RELIEFWEB_URL, params={"appname": appname}, json=body)
            if r.status_code >= 400:
                logger.error("ReliefWeb antwortet %s: %s", r.status_code, r.text[:500])
            r.raise_for_status()
            data = r.json().get("data", [])
            out += [d for d in (parse_disaster(e) for e in data) if d]
            if len(data) < 500:
                break
            offset += 500
        logger.info("Klima Katastrophen: %d", len(out))
        return out

    def displacement(self, client: httpx.Client) -> list:
        cid = (self.settings.idmc_client_id or "").strip()
        if not cid:
            return []
        items = self._get(client, IDMC_URL, params={"client_id": cid}).json()
        if isinstance(items, dict):
            items = items.get("results") or items.get("data") or []
        rows = aggregate_idmc(items)
        logger.info("Klima IDMC: %d Land-Monat-Werte", len(rows))
        return rows

    def run(self, db: Session) -> int:
        from app.models import Disaster, HumanitarianIndicator
        client = self._client or httpx.Client(timeout=60, follow_redirects=True,
                                              headers={"User-Agent": "crisisindata.org (Datenabruf)"})
        total = 0
        try:
            rows = self.series(client)
            try:
                rows += self.displacement(client)
            except Exception:
                logger.exception("Klima IDMC: Abruf fehlgeschlagen")
            total += upsert(db, HumanitarianIndicator, rows, INDEX, UPDATE_COLS)
            # Tageswerte nur fuer die letzten zwei Jahre behalten
            cutoff = datetime.now(timezone.utc).date() - timedelta(days=ERA5_DAYS + 7)
            db.execute(delete(HumanitarianIndicator).where(
                HumanitarianIndicator.conflict == CODE, HumanitarianIndicator.dataset == "temperature-era5",
                HumanitarianIndicator.indicator.in_((IND_ERA5[("day", "pi")], IND_ERA5[("day", "91")])),
                HumanitarianIndicator.period_start < cutoff))
            db.commit()
            try:
                dis = self.disasters(client)
                total += upsert(db, Disaster, dis, ["id"],
                                [c for c in dis[0] if c != "id"] if dis else ())
                db.commit()
            except Exception:
                db.rollback()
                logger.exception("Klima Katastrophen: Abruf fehlgeschlagen")
        finally:
            if self._client is None:
                client.close()
        return total


if __name__ == "__main__":
    from app.db import SessionLocal
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as s:
        print(ClimateCollector().run(s), "Zeilen")
