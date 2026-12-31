"""Number check: which source gives a figure quoted in an article, for which period and what it counts.

Compares a figure with every stored value of the crisis datasets: single values, national totals added up
from regions, yearly totals of the monthly ACLED series and refugee totals across host countries. It puts
the figures side by side and explains what each one counts. It does not judge whether a figure is right:
a figure without a match may come from a source this site does not collect.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.conflicts import CONFLICTS
from app.models import HumanitarianIndicator as H

DATASETS = ("food-security", "idps", "humanitarian-needs", "refugees", "conflict-events", "casualties", "funding")
# Funding rows carry the appeal name in admin1, refugee rows the whole country: adding up "regions" makes no sense
REGION_SUMS = ("food-security", "idps", "humanitarian-needs", "conflict-events", "casualties")
CLOSE = 0.10                 # also show values within 10 %
MIN_TOLERANCE = 0.005        # a match allows at least 0.5 % difference, for rounding in articles
LIMIT = 40

WHAT = {
    "conflict-events": "Recorded by ACLED from media, local partners and official reports. A count of reported events "
                       "and deaths, which is usually lower than the true toll. Monthly values.",
    "casualties": "Cumulative counts since 7 October 2023: for Gaza as reported by the Ministry of Health, for the "
                  "West Bank by UN OCHA, both compiled by Tech for Palestine.",
    "food-security": "People in a phase of acute food insecurity according to an IPC analysis of the analysed "
                     "population. Projections are estimates for a coming period, not counts.",
    "idps": "People displaced inside the country at the time of an IOM DTM survey round. A snapshot, not a "
            "cumulative total of everyone ever displaced.",
    "humanitarian-needs": "Planning figure from the UN Humanitarian Needs Overview for the year: people in need, "
                          "affected, targeted or reached by aid.",
    "refugees": "People from the country registered with UNHCR in another country at the end of the period.",
    "funding": "Money asked for in a UN appeal and money received, as recorded by OCHA FTS, in US dollars.",
}
DATASET_NAME = {"conflict-events": "Political violence (ACLED)", "casualties": "Casualties in Gaza and the West Bank",
                "food-security": "Food insecurity (IPC)", "idps": "Internally displaced people (IOM DTM)",
                "humanitarian-needs": "Humanitarian needs (OCHA HNO)", "refugees": "Refugees and asylum seekers (UNHCR)",
                "funding": "Humanitarian funding (OCHA FTS)"}
EVENT = {"political_violence": "political violence", "civilian_targeting": "attacks on civilians",
         "demonstration": "demonstrations"}
# Stored names (see app/collectors/hapi_collector.py) -> wording on the page
PREFIXES = [("IDPs (UNHCR)", "Internally displaced (UNHCR)"), ("IDPs", "Internally displaced"),
            ("In need", "People in need"), ("All ·", "Total ·"), ("Requirements", "Funding required"),
            ("Funding", "Funding received"), ("Refugee-like situation", "In a refugee-like situation")]
WORDS = [("(current)", "(current analysis)"), (" · All sectors", " · all sectors"), (" · Appeal", " · appeal")]
CASUALTY = {"killed_cum": "Killed", "injured_cum": "Injured", "killed_children_cum": "Children killed",
            "killed_women_cum": "Women killed", "press_killed_cum": "Journalists killed",
            "med_killed_cum": "Medical staff killed", "civdef_killed_cum": "Emergency responders killed",
            "settler_attacks_cum": "Settler attacks"}
UNITS = {"USD": "US dollars"}


# ---------------------------------------------------------------- parsing

MULTIPLIERS = [
    (r"(billion|billions|bn|bio|mrd|milliarden?)", 1e9),
    (r"(million|millions|mio|mn|m|millionen?)", 1e6),
    (r"(thousand|thousands|k|tsd|tausend)", 1e3),
]
_NUM = re.compile(r"(\d[\d.,\s\u00a0\u202f']*)")


@dataclass
class Figure:
    value: float
    half: float          # half the rounding step: "12 million" covers 11.5 to 12.5 million
    text: str


def parse_figure(text: str) -> Optional[Figure]:
    """Reads "12 million", "12.4m", "1,2 Mio.", "12,000,000", "12.000" or "640k". None if no figure is found."""
    raw = (text or "").strip().lower()
    if not raw or "%" in raw:
        return None
    m = _NUM.search(raw)
    if not m:
        return None
    digits = re.sub(r"[\s\u00a0\u202f']", "", m.group(1)).rstrip(".,")
    rest = raw[m.end():].strip()
    mult = 1.0
    for pattern, f in MULTIPLIERS:
        if re.match(pattern + r"\b\.?", rest):
            mult = f
            break
    if "," in digits and "." in digits:                 # the later one is the decimal mark
        dec = "," if digits.rfind(",") > digits.rfind(".") else "."
        th = "." if dec == "," else ","
        intpart, _, frac = digits.replace(th, "").partition(dec)
    else:
        sep = "," if "," in digits else ("." if "." in digits else "")
        parts = digits.split(sep) if sep else [digits]
        if sep and (len(parts) > 2 or (len(parts[-1]) == 3 and mult == 1.0)):
            intpart, frac = "".join(parts), ""            # thousands separators: 12,000,000 or 12.000
        elif sep:
            intpart, frac = parts[0], parts[1]            # decimal mark: 12.4 million, 1,2 Mio.
        else:
            intpart, frac = digits, ""
    try:
        mantissa = float(f"{intpart or 0}.{frac or 0}")
    except ValueError:
        return None
    decimals = len(frac)
    value = mantissa * mult
    if value <= 0:
        return None
    if decimals or mult != 1.0:
        step = 10 ** -decimals * mult
    else:                                                 # 12000000: rounded to the last digit that is not 0
        s = intpart.lstrip("0") or "0"
        step = 10 ** (len(s) - len(s.rstrip("0")))
    return Figure(value=value, half=step / 2, text=text.strip())


# ------------------------------------------------------------- candidates

@dataclass
class Hit:
    crisis: str
    dataset: str
    what: str
    area: str
    start: Optional[date]
    end: Optional[date]
    value: float
    unit: str
    source: str
    source_url: Optional[str]
    kind: str                         # value | regions | year | countries
    diff: float = 0.0                 # relative difference to the figure
    match: bool = False
    note: str = ""
    parts: int = 1
    extra: dict = field(default_factory=dict)


def label(dataset: str, indicator: str, crisis: str = "") -> str:
    """English name of a stored indicator."""
    ind = indicator or ""
    if dataset == "casualties":
        return CASUALTY.get(ind, ind.replace("_cum", "").replace("_", " ").capitalize() + ", cumulative")
    if dataset == "conflict-events":
        kind, _, etype = ind.partition(" · ")
        what = EVENT.get(etype, etype.replace("_", " "))
        return f"Deaths in {what}" if kind == "Fatalities" else f"Events of {what}"
    out = ind
    for a, b in PREFIXES:
        if out.startswith(a):
            out = b + out[len(a):]
            break
    for a, b in WORDS:
        out = out.replace(a, b)
    if dataset == "refugees":
        group, _, host = out.partition(" · ")
        return f"{group} from {crisis or 'the country'} in {host}" if host else group
    if dataset == "idps":
        return out.replace(" · ", ", ", 1)
    return out


def crisis_name(code: str) -> str:
    c = CONFLICTS.get(code)
    return (c.label_en or c.label) if c else code.title()


def _hit(r, kind: str, value: float, start, end, area: str, parts: int = 1, note: str = "") -> Hit:
    return Hit(crisis=r.conflict, dataset=r.dataset, what=label(r.dataset, r.indicator, crisis_name(r.conflict)),
               area=area, start=start, end=end, value=value, unit=UNITS.get(r.unit, r.unit or ""),
               source=r.source, source_url=r.source_url, kind=kind, parts=parts, note=note)


def _window(fig: Figure) -> tuple[float, float, float]:
    tol = max(fig.half, fig.value * MIN_TOLERANCE)
    lo, hi = min(fig.value - tol, fig.value * (1 - CLOSE)), max(fig.value + tol, fig.value * (1 + CLOSE))
    return tol, lo, hi


def candidates(db: Session, fig: Figure, crisis: Optional[str] = None) -> list[Hit]:
    tol, lo, hi = _window(fig)
    base = [H.dataset.in_(DATASETS), H.value.isnot(None)]
    if crisis:
        base.append(H.conflict == crisis)
    hits: list[Hit] = []

    # 1. single stored values (national or one region)
    for r in db.execute(select(H).where(*base, H.value.between(lo, hi)).limit(500)).scalars():
        hits.append(_hit(r, "value", r.value, r.period_start, r.period_end, r.admin1 or "Whole country"))

    # 2. national totals added up from regions, where no national value is stored
    cols = (H.conflict, H.dataset, H.indicator, H.period_start)
    sums = db.execute(
        select(*cols, func.sum(H.value), func.count(), func.max(H.period_end), func.min(H.source),
               func.min(H.source_url), func.min(H.unit))
        .where(*base, H.dataset.in_(REGION_SUMS), H.admin1 != "", ~H.admin1.contains("|"))
        .group_by(*cols).having(func.sum(H.value).between(lo, hi)).having(func.count() > 1)).all()
    national = set()
    if sums:
        national = {tuple(k) for k in db.execute(
            select(*cols).where(*base, H.admin1 == "", H.dataset.in_(REGION_SUMS))).all()}
    for c, ds, ind, start, total, n, end, src, url, unit in sums:
        if (c, ds, ind, start) in national:
            continue
        row = _Row(c, ds, ind, src, url, unit)
        hits.append(_hit(row, "regions", total, start, end, "Whole country", parts=n,
                         note=f"Sum of {n} regions"))

    # 3. calendar-year totals of the monthly ACLED series (articles often say "in 2025")
    monthly = db.execute(
        select(H.conflict, H.indicator, H.period_start, func.sum(H.value), func.min(H.source), func.min(H.source_url),
               func.min(H.unit))
        .where(*base, H.dataset == "conflict-events", ~H.admin1.contains("|"))
        .group_by(H.conflict, H.indicator, H.period_start)).all()
    years: dict = defaultdict(lambda: [0.0, 0, None, None, None])
    for c, ind, start, total, src, url, unit in monthly:
        if not start:
            continue
        y = years[(c, ind, start.year)]
        y[0] += total or 0
        y[1] += 1
        y[2], y[3], y[4] = src, url, unit
    today = date.today()
    for (c, ind, year), (total, months, src, url, unit) in years.items():
        if lo <= total <= hi and months > 1:
            row = _Row(c, "conflict-events", ind, src, url, unit)
            partial = year == today.year or months < 12
            hits.append(_hit(row, "year", total, date(year, 1, 1), date(year, 12, 31), "Whole country", parts=months,
                             note=f"Total of {months} months in {year}" + (", year not complete" if partial else "")))

    # 4. refugees: all host countries together, per group and reporting period
    groups = db.execute(
        select(H.conflict, H.indicator, H.period_start, H.value, H.period_end, H.source, H.source_url, H.unit)
        .where(*base, H.dataset == "refugees")).all()
    totals: dict = defaultdict(lambda: [0.0, 0, None, None, None, None])
    for c, ind, start, value, end, src, url, unit in groups:
        t = totals[(c, ind.split(" · ")[0], start)]
        t[0] += value or 0
        t[1] += 1
        t[2], t[3], t[4], t[5] = end, src, url, unit
    for (c, group, start), (total, n, end, src, url, unit) in totals.items():
        if n > 1 and lo <= total <= hi:
            row = _Row(c, "refugees", group, src, url, unit)
            hits.append(_hit(row, "countries", total, start, end, "All host countries", parts=n,
                             note=f"Sum of {n} host countries"))

    for h in hits:
        h.diff = (h.value - fig.value) / fig.value
        h.match = abs(h.value - fig.value) <= tol
    hits.sort(key=lambda h: (not h.match, abs(h.diff), -(h.end or h.start or date.min).toordinal()))
    return hits[:LIMIT]


@dataclass
class _Row:
    conflict: str
    dataset: str
    indicator: str
    source: str
    source_url: Optional[str]
    unit: str


def check(db: Session, text: str, crisis: Optional[str] = None) -> dict:
    """Everything the page and the API show for one figure."""
    fig = parse_figure(text)
    if not fig:
        return {"figure": None, "hits": []}
    hits = candidates(db, fig, crisis)
    tol, lo, hi = _window(fig)
    return {"figure": fig, "tolerance": tol, "low": lo, "high": hi, "hits": hits,
            "matches": sum(h.match for h in hits), "datasets": sorted({h.dataset for h in hits})}


def as_json(result: dict, base_url: str = "") -> dict:
    fig = result.get("figure")
    if not fig:
        return {"figure": None, "results": [], "error": "No figure found. Try something like 12 million or 640,000."}
    return {
        "figure": {"text": fig.text, "value": fig.value, "matches_between": [fig.value - result["tolerance"],
                                                                             fig.value + result["tolerance"]]},
        "results": [{
            "match": h.match, "difference_pct": round(h.diff * 100, 2), "value": h.value, "unit": h.unit,
            "crisis": crisis_name(h.crisis), "dataset": h.dataset, "what": h.what, "area": h.area,
            "period_start": h.start.isoformat() if h.start else None,
            "period_end": h.end.isoformat() if h.end else None, "kind": h.kind, "note": h.note,
            "source": h.source, "source_url": h.source_url, "counts": WHAT.get(h.dataset, ""),
        } for h in result["hits"]],
        "note": "Matches show where a figure could come from. No match does not mean the figure is wrong.",
    }


def pct(diff: float) -> str:
    """Difference for display: '±0 %', '+3.2 %', '−8 %'."""
    p = diff * 100
    if abs(p) < 0.05:
        return "±0 %"
    s = f"{abs(p):.1f}" if abs(p) < 10 else f"{abs(p):.0f}"
    return ("+" if p > 0 else "\u2212") + s + " %"


def crises() -> list[tuple[str, str]]:
    return [(c.code, c.label_en or c.label) for c in CONFLICTS.values() if c.code != "KLIMA"]
