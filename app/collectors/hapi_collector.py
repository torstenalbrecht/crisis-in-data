"""HDX HAPI (Humanitarian Data Exchange, OCHA): standardisierte humanitaere Kennzahlen.

  https://hapi.humdata.org/api/v2/<thema>?app_identifier=...&location_code=SDN

Kein Konto noetig, nur ein app_identifier (Base64 aus "anwendung:email"), einmalig erzeugen ueber
  https://hapi.humdata.org/api/v2/encode_app_identifier?application=konfliktmonitor&email=...
und als HAPI_APP_IDENTIFIER eintragen.

Datensaetze (HAPI_DATASETS, kommagetrennt):
  food-security        IPC-Phasen (Bevoelkerung je Phase, aktuell und Projektion)
  idps                 Binnenvertriebene (IOM DTM)
  humanitarian-needs   Menschen in Not je Sektor (Humanitarian Needs Overview)
  refugees             Gefluechtete/Asylsuchende mit Herkunft aus dem Konfliktland (UNHCR)
  conflict-events      Ereignisse und Todesopfer je Monat und Gebiet (ACLED, von HDX aggregiert)
  funding              Bedarf und Finanzierung der Hilfsaufrufe (OCHA FTS)

Laender (HAPI_COUNTRIES): die Krisen aus app/conflicts.py und -- mit "auto", dem Standard -- alle weiteren Laender
mit UN-Hilfsplan (HAPI metadata/location, has_hrp=true). Diese Laender stehen unter ihrem ISO3-Code (z. B. "AFG")
und erscheinen auf den Ortsseiten (/ort/afg). Leer = nur die Krisen; sonst eine Liste wie "AFG,SOM,HTI".

Gespeichert wird je Konflikt/Datensatz/Kennzahl/Teilgebiet(admin1)/Zeitraum ein Wert (Upsert).
Zeilen auf Kreisebene (admin2) werden verworfen, damit sich Werte nicht doppelt zaehlen -- ausser bei
conflict-events: HDX liefert ACLED je nach Land nur auf Kreisebene, dort wird auf admin1 summiert.
Zusaetzlich bleiben die Kreiswerte der letzten 13 Monate als eigener Datensatz "conflict-events-adm2"
(admin1 = "Provinz|Kreis") fuer die Bezirkskarte erhalten; aeltere Kreiswerte werden geloescht.

    python -m app.collectors.hapi_collector
"""
import logging
from datetime import date, datetime, timezone
from typing import Callable, Optional

import httpx
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import conflicts
from app.config import get_settings
from app.upsert import upsert

logger = logging.getLogger(__name__)

PAGE_SIZE = 10000
MAX_PAGES = 10
UPDATE_COLS = ("value", "unit", "period_end", "source", "source_url", "collected_at")

NEEDS_STATUS = {"INN": "Menschen in Not", "AFF": "Betroffene", "TGT": "Zielgruppe", "REA": "Erreicht",
                "all": "Gesamt"}
IPC_TYPE = {"current": "aktuell", "first projection": "Projektion 1", "second projection": "Projektion 2"}
REFUGEE_GROUP = {"REF": "Gefluechtete", "ASY": "Asylsuchende", "OIP": "Andere Schutzbeduerftige",
                 "ROC": "In fluechtlingsaehnlicher Lage", "IDP": "Binnenvertriebene (UNHCR)",
                 "STA": "Staatenlose", "OOC": "Andere"}


def _day(v) -> Optional[date]:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _num(v) -> Optional[float]:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _is_total(v) -> bool:
    return (v is None) or str(v).strip().lower() in ("", "all", "total")


def _admin2(row: dict) -> bool:
    return bool(row.get("admin2_name") or row.get("admin2_code"))


def _base(row: dict, code: str, dataset: str, indicator: str, value, source: str) -> dict:
    return {
        "conflict": code, "dataset": dataset, "indicator": indicator[:256],
        "admin1": (row.get("admin1_name") or "")[:256], "value": _num(value), "unit": "Personen",
        "period_start": _day(row.get("reference_period_start")), "period_end": _day(row.get("reference_period_end")),
        "source": source[:128], "source_url": "https://data.humdata.org/hapi",
        "collected_at": datetime.now(timezone.utc),
    }


def map_food_security(row: dict, code: str) -> Optional[dict]:
    if _admin2(row):
        return None
    phase = str(row.get("ipc_phase") or "").strip()
    if not phase:
        return None
    kind = IPC_TYPE.get(str(row.get("ipc_type") or "").lower(), row.get("ipc_type") or "")
    name = "Bevoelkerung analysiert" if phase.lower() == "all" else f"IPC Phase {phase}"
    return _base(row, code, "food-security", f"{name} ({kind})" if kind else name,
                 row.get("population_in_phase"), "IPC via HDX HAPI")


def map_idps(row: dict, code: str) -> Optional[dict]:
    if _admin2(row):
        return None
    parts = ["Binnenvertriebene"]
    for k in ("assessment_type", "operation", "reporting_round"):
        if row.get(k) not in (None, ""):
            parts.append(str(row[k]))
    return _base(row, code, "idps", " · ".join(parts), row.get("population"), "IOM DTM via HDX HAPI")


def map_needs(row: dict, code: str) -> Optional[dict]:
    if _admin2(row) or not _is_total(row.get("category")):
        return None
    status = NEEDS_STATUS.get(str(row.get("population_status") or ""), row.get("population_status") or "")
    sector = row.get("sector_name") or row.get("sector_code") or "Alle Sektoren"
    return _base(row, code, "humanitarian-needs", f"{status} · {sector}", row.get("population"),
                 "OCHA HNO via HDX HAPI")


def map_refugees(row: dict, code: str) -> Optional[dict]:
    if not (_is_total(row.get("gender")) and _is_total(row.get("age_range"))):
        return None
    group = REFUGEE_GROUP.get(str(row.get("population_group") or ""), row.get("population_group") or "Personen")
    asylum = row.get("asylum_location_name") or row.get("asylum_location_code") or "?"
    r = _base(row, code, "refugees", f"{group} · {asylum}", row.get("population"), "UNHCR via HDX HAPI")
    r["admin1"] = ""
    return r


# conflict-events: ACLED-Kategorien in HDX (nicht ueberschneidungsfrei: civilian_targeting ist Teilmenge
# von political_violence, siehe HAPI-Doku)
EVENT_TYPES = ("political_violence", "civilian_targeting", "demonstration")
EVENTS_SINCE = date(2018, 1, 1)      # aeltere Monate braucht keine Grafik; haelt die Tabelle klein
ADM2_DATASET = "conflict-events-adm2"
ADM2_TYPES = ("political_violence", "civilian_targeting")
ADM2_DAYS = 400                      # Kreiswerte fuer die Karte: gut 13 Monate


def adm2_since(today: Optional[date] = None) -> date:
    from datetime import timedelta
    return (today or datetime.now(timezone.utc).date()) - timedelta(days=ADM2_DAYS)


def map_conflict_events(row: dict, code: str, today: Optional[date] = None) -> list:
    etype = str(row.get("event_type") or "").strip().lower()
    start = _day(row.get("reference_period_start"))
    if etype not in EVENT_TYPES or (start and start < EVENTS_SINCE):
        return []
    out = []
    for kind, field, unit in (("Ereignisse", "events", "Ereignisse"), ("Todesopfer", "fatalities", "Personen")):
        r = _base(row, code, "conflict-events", f"{kind} · {etype}", row.get(field), "ACLED via HDX HAPI")
        r["unit"] = unit
        out.append(r)
    adm2 = (row.get("admin2_name") or "").strip()
    if adm2 and etype in ADM2_TYPES and start and start >= adm2_since(today):
        for r in out[:2]:
            k = dict(r, dataset=ADM2_DATASET, admin1=f"{r['admin1']}|{adm2}"[:256])
            out.append(k)
    return out


def map_funding(row: dict, code: str) -> list:
    appeal = " · ".join(str(row[k]) for k in ("appeal_type", "appeal_code") if row.get(k)) or "Aufruf"
    out = []
    for kind, field in (("Bedarf", "requirements_usd"), ("Finanziert", "funding_usd")):
        r = _base(row, code, "funding", f"{kind} · {appeal}", row.get(field), "OCHA FTS via HDX HAPI")
        r["unit"] = "USD"
        r["admin1"] = (row.get("appeal_name") or "")[:256]       # Name des Aufrufs, damit er sichtbar bleibt
        out.append(r)
    return out


# Datensatz -> (Pfad, Name des Laender-Parameters, Umwandlung)
DATASETS: dict[str, tuple[str, str, Callable]] = {
    "food-security": ("food-security-nutrition-poverty/food-security", "location_code", map_food_security),
    "idps": ("affected-people/idps", "location_code", map_idps),
    "humanitarian-needs": ("affected-people/humanitarian-needs", "location_code", map_needs),
    "refugees": ("affected-people/refugees-persons-of-concern", "origin_location_code", map_refugees),
    "conflict-events": ("coordination-context/conflict-events", "location_code", map_conflict_events),
    "funding": ("coordination-context/funding", "location_code", map_funding),
}
# Rueckfall, falls HAPI die Laenderliste nicht liefert: Laender mit UN-Hilfsplan (Global Humanitarian Overview)
FALLBACK_HRP = ("AFG", "BFA", "CAF", "CMR", "COD", "COL", "ETH", "GTM", "HND", "HTI", "MLI", "MMR", "MOZ", "NER",
                "NGA", "PSE", "SDN", "SLV", "SOM", "SSD", "SYR", "TCD", "UKR", "VEN", "YEM")

# Werte mehrerer Rohzeilen derselben Kennzahl/Gebiet/Zeitraum werden addiert (Kreise -> Gebiet)
SUMMED = {"conflict-events"}


class HapiCollector:
    source_name = "hdx_hapi"

    def __init__(self, client: Optional[httpx.Client] = None, settings=None):
        self.settings = settings or get_settings()
        self._client = client

    def fetch_dataset(self, client: httpx.Client, dataset: str, iso3: str) -> list:
        path, country_param, _ = DATASETS[dataset]
        url = f"{self.settings.hapi_base_url.rstrip('/')}/{path}"
        out = []
        for page in range(MAX_PAGES):
            resp = client.get(url, params={
                "app_identifier": self.settings.hapi_app_identifier, country_param: iso3,
                "output_format": "json", "limit": PAGE_SIZE, "offset": page * PAGE_SIZE,
            })
            resp.raise_for_status()
            data = resp.json().get("data") or []
            out.extend(data)
            if len(data) < PAGE_SIZE:
                break
        return out

    def hrp_locations(self, client: httpx.Client) -> list:
        """ISO3-Codes aller Laender mit UN-Hilfsplan laut HAPI; bei einem Fehler die feste Liste."""
        url = f"{self.settings.hapi_base_url.rstrip('/')}/metadata/location"
        try:
            resp = client.get(url, params={"app_identifier": self.settings.hapi_app_identifier, "has_hrp": "true",
                                           "output_format": "json", "limit": 1000})
            resp.raise_for_status()
            codes = sorted({str(r.get("code") or "").upper() for r in resp.json().get("data") or []} - {""})
            if codes:
                return codes
            logger.warning("HAPI: leere Laenderliste -- nehme die feste Liste")
        except Exception:
            logger.exception("HAPI: Laenderliste nicht abrufbar -- nehme die feste Liste")
        return list(FALLBACK_HRP)

    def country_codes(self, client: httpx.Client) -> list:
        """[(code, iso3)]: zuerst die Krisen, dann weitere Laender (HAPI_COUNTRIES) unter ihrem ISO3-Code."""
        crises = [(c, conflicts.get(c).iso3) for c in conflicts.enabled_codes()]
        setting = (getattr(self.settings, "hapi_countries", "") or "").strip()
        if not setting:
            return crises
        extra = self.hrp_locations(client) if setting.lower() == "auto" else \
            [x.strip().upper() for x in setting.split(",") if x.strip()]
        covered = {iso for _, iso in crises}
        return crises + [(iso, iso) for iso in extra if len(iso) == 3 and iso.isalpha() and iso not in covered]

    def rows_for(self, dataset: str, raw_rows: list, code: str) -> list:
        mapper = DATASETS[dataset][2]
        rows = {}
        for raw in raw_rows:
            mapped = mapper(raw, code)
            for r in (mapped if isinstance(mapped, list) else [mapped]):
                if not r or r["value"] is None:
                    continue
                key = (r["conflict"], r["dataset"], r["indicator"], r["admin1"], r["period_start"])
                if dataset in SUMMED and key in rows:
                    rows[key]["value"] += r["value"]
                else:
                    rows[key] = r      # gleiche Kennzahl doppelt geliefert: letzte gewinnt (ein Upsert je Zeile)
        return list(rows.values())

    def run(self, db: Session) -> int:
        from app.models import HumanitarianIndicator
        if not self.settings.hapi_app_identifier:
            logger.warning("HAPI_APP_IDENTIFIER fehlt -- HDX HAPI wird uebersprungen.")
            return 0
        client = self._client or httpx.Client(timeout=60)
        total = 0
        try:
            for code, iso3 in self.country_codes(client):
                for dataset in self.settings.hapi_dataset_list:
                    if dataset not in DATASETS:
                        logger.warning("Unbekannter HAPI-Datensatz %r -- uebersprungen", dataset)
                        continue
                    try:
                        rows = self.rows_for(dataset, self.fetch_dataset(client, dataset, iso3), code)
                        total += upsert(db, HumanitarianIndicator, rows,
                                        ["conflict", "dataset", "indicator", "admin1", "period_start"], UPDATE_COLS)
                        if dataset == "conflict-events":
                            db.execute(delete(HumanitarianIndicator).where(
                                HumanitarianIndicator.conflict == code, HumanitarianIndicator.dataset == ADM2_DATASET,
                                HumanitarianIndicator.period_start < adm2_since()))
                        db.commit()
                        logger.info("HAPI %s %s: %d Kennzahlen", code, dataset, len(rows))
                    except Exception:
                        db.rollback()
                        logger.exception("HAPI %s %s fehlgeschlagen", code, dataset)
        finally:
            if self._client is None:
                client.close()
        return total


if __name__ == "__main__":
    from app.db import SessionLocal
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as s:
        HapiCollector().run(s)
