"""HDX HAPI (Humanitarian Data Exchange, OCHA): standardised humanitarian indicators.

  https://hapi.humdata.org/api/v2/<topic>?app_identifier=...&location_code=SDN

No account needed, only an app_identifier (Base64 of "application:email"), create it once via
  https://hapi.humdata.org/api/v2/encode_app_identifier?application=konfliktmonitor&email=...
and enter it as HAPI_APP_IDENTIFIER.

Datasets (HAPI_DATASETS, comma-separated):
  food-security        IPC phases (population per phase, current and projection)
  idps                 internally displaced people (IOM DTM)
  humanitarian-needs   people in need per sector (Humanitarian Needs Overview)
  refugees             refugees/asylum seekers originating from the conflict country (UNHCR)
  conflict-events      events and fatalities per month and area (ACLED, aggregated by HDX)
  funding              requirements and funding of the appeals (OCHA FTS)

Countries (HAPI_COUNTRIES): the crises from app/conflicts.py and -- with "auto", the default -- all other countries
with a UN response plan (HAPI metadata/location, has_hrp=true). These countries are stored under their ISO3 code (e.g. "AFG")
and appear on the place pages (/ort/afg). Empty = only the crises; otherwise a list such as "AFG,SOM,HTI".

One value is stored per conflict/dataset/indicator/subdivision(admin1)/period (upsert).
Rows at district level (admin2) are discarded so that values are not counted twice -- except for
conflict-events: depending on the country HDX only provides ACLED at district level, there it is summed up to admin1.
In addition the district values of the last 13 months are kept as a separate dataset "conflict-events-adm2"
(admin1 = "Province|District") for the district map; older district values are deleted.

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

# Stored names of the indicators (English since migration 0023; earlier versions stored German names)
NEEDS_STATUS = {"INN": "In need", "AFF": "Affected", "TGT": "Targeted", "REA": "Reached", "all": "All"}
IPC_TYPE = {"current": "current", "first projection": "first projection", "second projection": "second projection"}
REFUGEE_GROUP = {"REF": "Refugees", "ASY": "Asylum seekers", "OIP": "Others of concern",
                 "ROC": "Refugee-like situation", "IDP": "IDPs (UNHCR)", "STA": "Stateless", "OOC": "Others"}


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
        "admin1": (row.get("admin1_name") or "")[:256], "value": _num(value), "unit": "people",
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
    name = "Population analysed" if phase.lower() == "all" else f"IPC Phase {phase}"
    return _base(row, code, "food-security", f"{name} ({kind})" if kind else name,
                 row.get("population_in_phase"), "IPC via HDX HAPI")


def map_idps(row: dict, code: str) -> Optional[dict]:
    if _admin2(row):
        return None
    parts = ["IDPs"]
    for k in ("assessment_type", "operation", "reporting_round"):
        if row.get(k) not in (None, ""):
            parts.append(str(row[k]))
    return _base(row, code, "idps", " · ".join(parts), row.get("population"), "IOM DTM via HDX HAPI")


def map_needs(row: dict, code: str) -> Optional[dict]:
    if _admin2(row) or not _is_total(row.get("category")):
        return None
    status = NEEDS_STATUS.get(str(row.get("population_status") or ""), row.get("population_status") or "")
    sector = row.get("sector_name") or row.get("sector_code") or "All sectors"
    return _base(row, code, "humanitarian-needs", f"{status} · {sector}", row.get("population"),
                 "OCHA HNO via HDX HAPI")


def map_refugees(row: dict, code: str) -> Optional[dict]:
    if not (_is_total(row.get("gender")) and _is_total(row.get("age_range"))):
        return None
    group = REFUGEE_GROUP.get(str(row.get("population_group") or ""), row.get("population_group") or "People")
    asylum = row.get("asylum_location_name") or row.get("asylum_location_code") or "?"
    r = _base(row, code, "refugees", f"{group} · {asylum}", row.get("population"), "UNHCR via HDX HAPI")
    r["admin1"] = ""
    return r


# conflict-events: ACLED categories in HDX (they overlap: civilian_targeting is a subset
# of political_violence, see the HAPI docs)
EVENT_TYPES = ("political_violence", "civilian_targeting", "demonstration")
EVENTS_SINCE = date(2018, 1, 1)      # no chart needs older months; keeps the table small
ADM2_DATASET = "conflict-events-adm2"
ADM2_TYPES = ("political_violence", "civilian_targeting")
ADM2_DAYS = 400                      # district values for the map: a good 13 months


def adm2_since(today: Optional[date] = None) -> date:
    from datetime import timedelta
    return (today or datetime.now(timezone.utc).date()) - timedelta(days=ADM2_DAYS)


def map_conflict_events(row: dict, code: str, today: Optional[date] = None) -> list:
    etype = str(row.get("event_type") or "").strip().lower()
    start = _day(row.get("reference_period_start"))
    if etype not in EVENT_TYPES or (start and start < EVENTS_SINCE):
        return []
    out = []
    for kind, field, unit in (("Events", "events", "events"), ("Fatalities", "fatalities", "people")):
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
    appeal = " · ".join(str(row[k]) for k in ("appeal_type", "appeal_code") if row.get(k)) or "Appeal"
    out = []
    for kind, field in (("Requirements", "requirements_usd"), ("Funding", "funding_usd")):
        r = _base(row, code, "funding", f"{kind} · {appeal}", row.get(field), "OCHA FTS via HDX HAPI")
        r["unit"] = "USD"
        r["admin1"] = (row.get("appeal_name") or "")[:256]       # name of the appeal, so that it stays visible
        out.append(r)
    return out


# dataset -> (path, name of the country parameter, conversion)
DATASETS: dict[str, tuple[str, str, Callable]] = {
    "food-security": ("food-security-nutrition-poverty/food-security", "location_code", map_food_security),
    "idps": ("affected-people/idps", "location_code", map_idps),
    "humanitarian-needs": ("affected-people/humanitarian-needs", "location_code", map_needs),
    "refugees": ("affected-people/refugees-persons-of-concern", "origin_location_code", map_refugees),
    "conflict-events": ("coordination-context/conflict-events", "location_code", map_conflict_events),
    "funding": ("coordination-context/funding", "location_code", map_funding),
}
# Fallback if HAPI does not deliver the list of countries: countries with a UN response plan (Global Humanitarian Overview)
FALLBACK_HRP = ("AFG", "BFA", "CAF", "CMR", "COD", "COL", "ETH", "GTM", "HND", "HTI", "MLI", "MMR", "MOZ", "NER",
                "NGA", "PSE", "SDN", "SLV", "SOM", "SSD", "SYR", "TCD", "UKR", "VEN", "YEM")

# Values of several raw rows of the same indicator/area/period are added up (districts -> area)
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
        """ISO3 codes of all countries with a UN response plan according to HAPI; on an error the fixed list."""
        url = f"{self.settings.hapi_base_url.rstrip('/')}/metadata/location"
        try:
            resp = client.get(url, params={"app_identifier": self.settings.hapi_app_identifier, "has_hrp": "true",
                                           "output_format": "json", "limit": 1000})
            resp.raise_for_status()
            codes = sorted({str(r.get("code") or "").upper() for r in resp.json().get("data") or []} - {""})
            if codes:
                return codes
            logger.warning("HAPI: empty list of countries -- using the fixed list")
        except Exception:
            logger.exception("HAPI: could not fetch the list of countries -- using the fixed list")
        return list(FALLBACK_HRP)

    def country_codes(self, client: httpx.Client) -> list:
        """[(code, iso3)]: first the crises, then other countries (HAPI_COUNTRIES) under their ISO3 code."""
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
                    rows[key] = r      # same indicator delivered twice: the last one wins (one upsert per row)
        return list(rows.values())

    def run(self, db: Session) -> int:
        from app.models import HumanitarianIndicator
        if not self.settings.hapi_app_identifier:
            logger.warning("HAPI_APP_IDENTIFIER is missing -- skipping HDX HAPI.")
            return 0
        client = self._client or httpx.Client(timeout=60)
        total = 0
        try:
            for code, iso3 in self.country_codes(client):
                for dataset in self.settings.hapi_dataset_list:
                    if dataset not in DATASETS:
                        logger.warning("Unknown HAPI dataset %r -- skipped", dataset)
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
                        logger.info("HAPI %s %s: %d indicators", code, dataset, len(rows))
                    except Exception:
                        db.rollback()
                        logger.exception("HAPI %s %s failed", code, dataset)
        finally:
            if self._client is None:
                client.close()
        return total


if __name__ == "__main__":
    from app.db import SessionLocal
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as s:
        HapiCollector().run(s)
