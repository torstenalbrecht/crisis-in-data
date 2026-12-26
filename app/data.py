"""Abfragen fuer die Seiten: Zeitreihen und Kennzahlen je Konflikt, fertig fuer Diagramme.

Alles kommt aus humanitarian_indicators (HDX HAPI und Opferzahlen) sowie den Linklisten in posts.
Keine Web-Abhaengigkeiten; jede Funktion liefert einfache dicts/listen.
"""
from __future__ import annotations

from collections import defaultdict, namedtuple
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import conflicts

PV, CIV = "political_violence", "civilian_targeting"
_R = namedtuple("_R", "indicator admin1 value period_start")


def _today() -> date:
    return datetime.now(timezone.utc).date()


def _rows(db: Session, code: str, dataset: str, like: Optional[str] = None, admin1: Optional[str] = None,
          admin1_prefix: Optional[str] = None) -> list:
    """admin1: nur dieses Teilgebiet (Ortsseiten); admin1_prefix: alle Kreise eines Gebiets ("Provinz|")."""
    from app.models import HumanitarianIndicator as H
    stmt = select(H.indicator, H.admin1, H.value, H.period_start, H.period_end, H.source, H.collected_at).where(
        H.conflict == code, H.dataset == dataset, H.value.is_not(None))
    if like:
        stmt = stmt.where(H.indicator.like(like))
    if admin1 is not None:
        stmt = stmt.where(H.admin1 == admin1)
    if admin1_prefix is not None:
        stmt = stmt.where(H.admin1.startswith(admin1_prefix, autoescape=True))
    return db.execute(stmt).all()


def _month(d: date) -> date:
    return d.replace(day=1)


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, 1)


# ── Gewalt (ACLED, von HDX monatlich aggregiert) ───────────────────────────────────────────────

def violence_monthly(db: Session, code: str, months: int = 24, admin1: Optional[str] = None,
                     dataset: str = "conflict-events") -> list:
    """Je Monat: Ereignisse und Todesopfer politischer Gewalt, davon gezielt gegen Zivilisten.
    Aelteste zuerst, bis zum juengsten Monat mit Daten; fehlende Monate dazwischen mit 0."""
    acc: dict = defaultdict(lambda: {"events": 0.0, "fatalities": 0.0, "civ_events": 0.0, "civ_fatalities": 0.0})
    for ind, _adm, val, start, *_ in _rows(db, code, dataset, admin1=admin1):
        if not start:
            continue
        kind, _, etype = ind.partition(" · ")
        key = {(PV, "Ereignisse"): "events", (PV, "Todesopfer"): "fatalities",
               (CIV, "Ereignisse"): "civ_events", (CIV, "Todesopfer"): "civ_fatalities"}.get((etype, kind))
        if key:
            acc[_month(start)][key] += val
    if not acc:
        return []
    last = max(acc)
    first = max(min(acc), _add_months(last, -(months - 1)))
    out, m = [], first
    while m <= last:
        v = acc.get(m, {"events": 0.0, "fatalities": 0.0, "civ_events": 0.0, "civ_fatalities": 0.0})
        out.append({"x": m, **{k: int(round(x)) for k, x in v.items()}})
        m = _add_months(m, 1)
    return out


def violence_regions(db: Session, code: str, months: int = 3, limit: int = 12, admin1: Optional[str] = None) -> dict:
    """Todesopfer und Ereignisse je Gebiet (admin1) in den letzten `months` Monaten mit Daten. Mit admin1: je Kreis
    innerhalb dieses Gebiets (aus den Kreiswerten der letzten 13 Monate)."""
    if admin1:
        rows = [_R(r.indicator, r.admin1.split("|", 1)[1], r.value, r.period_start)
                for r in _rows(db, code, "conflict-events-adm2", admin1_prefix=f"{admin1}|") if r.period_start]
    else:
        rows = [r for r in _rows(db, code, "conflict-events") if r.period_start]
    if not rows:
        return {"items": [], "since": None, "until": None}
    last = max(_month(r.period_start) for r in rows)
    since = _add_months(last, -(months - 1))
    acc: dict = defaultdict(lambda: {"events": 0.0, "fatalities": 0.0, "civ_fatalities": 0.0})
    for ind, adm, val, start, *_ in rows:
        if _month(start) < since or not adm:
            continue
        kind, _, etype = ind.partition(" · ")
        if etype == PV:
            acc[adm]["events" if kind == "Ereignisse" else "fatalities"] += val
        elif etype == CIV and kind == "Todesopfer":
            acc[adm]["civ_fatalities"] += val
    items = sorted(({"label": a, **{k: int(round(x)) for k, x in v.items()}} for a, v in acc.items()),
                   key=lambda r: (-r["fatalities"], -r["events"]))
    return {"items": items[:limit], "since": since, "until": last}


# ── Opferzahlen Gaza und Westjordanland (Tech for Palestine) ──────────────────────────────────

def casualties(db: Session, area: str, weeks: int = 52) -> Optional[dict]:
    """Letzte Werte, Todesopfer je Woche (aus der Differenz der kumulierten Zahl) und Verlauf."""
    rows = [r for r in _rows(db, "GAZA", "casualties") if r.admin1 == area and r.period_start]
    if not rows:
        return None
    by_ind: dict = defaultdict(dict)
    for ind, _adm, val, start, *_ in rows:
        by_ind[ind][start] = val
    cum = by_ind.get("killed_cum") or {}
    latest_day = max(cum) if cum else max(r.period_start for r in rows)
    latest = {ind: s[max(s)] for ind, s in by_ind.items() if s}
    # Wochenende (Sonntag) -> letzter kumulierter Stand der Woche
    week_end: dict = {}
    for d in sorted(cum):
        week_end[d + timedelta(days=6 - d.weekday())] = cum[d]
    ordered = sorted(week_end.items())
    # nur abgeschlossene Wochen (die laufende Woche waere sonst kuenstlich niedrig)
    weekly = [{"x": we - timedelta(days=6), "killed": max(0, int(v - ordered[i - 1][1]))}
              for i, (we, v) in enumerate(ordered) if i > 0 and we <= latest_day]
    return {"area": area, "latest_day": latest_day, "latest": latest, "weekly": weekly[-weeks:],
            "cumulative": [{"x": we, "killed_cum": int(v)} for we, v in ordered],
            "source": rows[0].source}


# ── Ernaehrungslage (IPC) ─────────────────────────────────────────────────────────────────────

def _national(rows: list) -> list:
    nat = [r for r in rows if r.admin1 == ""]
    return nat or rows


def ipc(db: Session, code: str, admin1: Optional[str] = None) -> Optional[dict]:
    """Juengste aktuelle IPC-Analyse: Menschen je Phase (landesweit oder ueber Gebiete summiert),
    dazu die juengste Projektion und der Verlauf von Phase 3+ ueber alle Analysen. Mit admin1: nur dieses Gebiet."""
    rows = _rows(db, code, "food-security", admin1=admin1)
    if not rows:
        return None

    def analysis(kind: str) -> Optional[dict]:
        sel = [r for r in rows if r.indicator.endswith(f"({kind})") and r.period_start]
        if not sel:
            return None
        latest = max(r.period_start for r in sel)
        cur = _national([r for r in sel if r.period_start == latest])
        phases = {}
        for p in ("1", "2", "3", "4", "5"):
            phases[p] = sum(r.value for r in cur if r.indicator == f"IPC Phase {p} ({kind})")
        analysed = sum(r.value for r in cur if r.indicator.startswith("Bevoelkerung analysiert"))
        p3 = sum(r.value for r in cur if r.indicator == f"IPC Phase 3+ ({kind})") or sum(
            phases[p] for p in ("3", "4", "5"))
        ends = [r.period_end for r in cur if r.period_end]
        return {"period_start": latest, "period_end": max(ends) if ends else None, "phases": phases,
                "analysed": analysed or sum(phases.values()), "p3plus": p3, "p5": phases["5"],
                "source": cur[0].source}

    current = analysis("aktuell")
    if not current:
        return None
    trend = []
    starts = sorted({r.period_start for r in rows if r.period_start and r.indicator.endswith("(aktuell)")})
    for s in starts:
        cur = _national([r for r in rows if r.period_start == s and r.indicator.endswith("(aktuell)")])
        p3 = sum(r.value for r in cur if r.indicator == "IPC Phase 3+ (aktuell)") or sum(
            r.value for r in cur if r.indicator in ("IPC Phase 3 (aktuell)", "IPC Phase 4 (aktuell)",
                                                     "IPC Phase 5 (aktuell)"))
        p5 = sum(r.value for r in cur if r.indicator == "IPC Phase 5 (aktuell)")
        trend.append({"x": s, "p3plus": int(p3), "p5": int(p5)})
    return {"current": current, "projection": analysis("Projektion 1"), "trend": trend}


# ── Vertreibung ───────────────────────────────────────────────────────────────────────────────

def idps(db: Session, code: str, points: int = 36, admin1: Optional[str] = None) -> dict:
    """Binnenvertriebene je Erhebungszeitpunkt. Mehrere Erhebungsarten im selben Zeitraum werden nicht
    addiert: es zaehlt die groesste Reihe (je Reihe ueber Gebiete summiert)."""
    per: dict = defaultdict(lambda: defaultdict(float))
    src = ""
    for ind, adm, val, start, _e, source, _c in _rows(db, code, "idps", admin1=admin1):
        if start:
            per[start][ind] += val
            src = source
    series = [{"x": s, "value": int(max(v.values()))} for s, v in sorted(per.items())]
    return {"series": series[-points:], "latest": series[-1] if series else None, "source": src}


def refugees(db: Session, code: str, limit: int = 10) -> dict:
    """Gefluechtete und Asylsuchende aus dem Konfliktland: juengster Stand je Aufnahmeland, dazu Verlauf."""
    rows = [r for r in _rows(db, code, "refugees") if r.period_start and
            r.indicator.split(" · ")[0] in ("Gefluechtete", "Asylsuchende")]
    if not rows:
        return {"items": [], "total": None, "as_of": None, "series": [], "source": ""}
    latest = max(r.period_start for r in rows)
    by_country: dict = defaultdict(float)
    for r in rows:
        if r.period_start == latest:
            by_country[r.indicator.split(" · ", 1)[-1]] += r.value
    per_period: dict = defaultdict(float)
    for r in rows:
        per_period[r.period_start] += r.value
    items = sorted(({"label": k, "value": int(v)} for k, v in by_country.items()), key=lambda x: -x["value"])
    return {"items": items[:limit], "others": int(sum(i["value"] for i in items[limit:])),
            "total": int(sum(by_country.values())), "as_of": latest, "source": rows[0].source,
            "series": [{"x": k, "value": int(v)} for k, v in sorted(per_period.items())]}


# ── Bedarf und Finanzierung ───────────────────────────────────────────────────────────────────

def needs(db: Session, code: str, limit: int = 8, admin1: Optional[str] = None) -> dict:
    """Menschen in Not: juengste Erhebung, sektoruebergreifend (groesster Wert) und je Sektor."""
    rows = [r for r in _rows(db, code, "humanitarian-needs", "Menschen in Not%", admin1=admin1) if r.period_start]
    if not rows:
        return {"total": None, "sectors": [], "as_of": None, "source": ""}
    latest = max(r.period_start for r in rows)
    cur = _national([r for r in rows if r.period_start == latest])
    by_sector: dict = defaultdict(float)
    for r in cur:
        by_sector[r.indicator.split(" · ", 1)[-1]] += r.value
    total = by_sector.pop("Alle Sektoren", None) or by_sector.pop("Intersectoral", None) or max(by_sector.values())
    sectors = sorted(({"label": k, "value": int(v)} for k, v in by_sector.items()), key=lambda x: -x["value"])
    return {"total": int(total), "sectors": sectors[:limit], "as_of": latest, "source": cur[0].source}


def funding(db: Session, code: str, years: int = 6) -> list:
    """Je Jahr: Bedarf und Finanzierung aller Hilfsaufrufe (USD), aelteste zuerst."""
    acc: dict = defaultdict(lambda: {"required": 0.0, "funded": 0.0})
    for ind, _adm, val, start, *_ in _rows(db, code, "funding"):
        if not start:
            continue
        kind = ind.split(" · ", 1)[0]
        acc[start.year]["required" if kind == "Bedarf" else "funded"] += val
    out = []
    for y in sorted(acc)[-years:]:
        req, fun = acc[y]["required"], acc[y]["funded"]
        out.append({"x": date(y, 1, 1), "year": y, "required": req, "funded": fun,
                    "pct": round(100 * fun / req) if req else None})
    return out


# ── Linklisten ────────────────────────────────────────────────────────────────────────────────

def documents(db: Session, code: str, source: str, limit: int = 8) -> list:
    from app.models import Post
    stmt = (select(Post).where(Post.is_filtered_out.is_(False), Post.source == source, Post.bundesland == code)
            .order_by(Post.published_at.desc()).limit(limit))
    return [{"title": (p.text or "").split("\n", 1)[0][:220], "url": p.url, "channel": p.channel_or_account,
             "published_at": p.published_at} for p in db.scalars(stmt)]


# ── Einordnung ────────────────────────────────────────────────────────────────────────────────

def briefs(db: Session, code: str, lang: str, limit: int = 6) -> list:
    """Woechentliche KI-Einordnung; leer, solange KI-Texte abgeschaltet sind (AI_TEXTS)."""
    from app.config import get_settings
    from app.models import Brief
    if not get_settings().ai_texts:
        return []
    rows = db.scalars(select(Brief).where(Brief.conflict == code, Brief.lang == lang)
                      .order_by(Brief.week_start.desc()).limit(limit))
    return [{"week_start": b.week_start, "text": b.text, "created_at": b.created_at} for b in rows]


# ── Zusammenstellung je Seite ─────────────────────────────────────────────────────────────────

def freshness(db: Session, code: str) -> dict:
    """Juengster Zeitraum und letzter Abruf je Datensatz."""
    from app.models import HumanitarianIndicator as H
    rows = db.execute(select(H.dataset, func.max(H.period_start), func.max(H.collected_at))
                      .where(H.conflict == code).group_by(H.dataset)).all()
    return {d: {"period": p, "collected": c} for d, p, c in rows}


def headline(db: Session, code: str, v: Optional[list] = None, cas: Optional[dict] = None,
             food: Optional[dict] = None, disp: Optional[dict] = None, need: Optional[dict] = None,
             fund: Optional[list] = None) -> list:
    """Kacheln oben auf der Seite. Jede Kachel: key (i18n), value, as_of, source, optional delta."""
    v = violence_monthly(db, code, months=2) if v is None else v
    tiles = []
    if v:
        last = v[-1]
        prev = v[-2] if len(v) > 1 else None
        tiles.append({"key": "tile.fatalities_month", "value": last["fatalities"], "as_of": last["x"], "month": True,
                      "delta": (last["fatalities"] - prev["fatalities"]) if prev else None,
                      "source": "ACLED via HDX HAPI"})
    if cas:
        tiles.append({"key": "tile.killed_total", "value": cas["latest"].get("killed_cum"),
                      "as_of": cas["latest_day"], "source": cas["source"]})
    if food and food.get("current"):
        c = food["current"]
        tiles.append({"key": "tile.ipc3", "value": c["p3plus"], "as_of": c["period_start"], "month": True,
                      "source": c["source"], "share": (c["p3plus"] / c["analysed"]) if c["analysed"] else None})
    if disp and disp.get("latest"):
        tiles.append({"key": "tile.idps", "value": disp["latest"]["value"], "as_of": disp["latest"]["x"],
                      "month": True, "source": disp["source"]})
    if need and need.get("total"):
        tiles.append({"key": "tile.need", "value": need["total"], "as_of": need["as_of"], "year": True,
                      "source": need["source"]})
    if fund:
        f = fund[-1]
        if f["pct"] is not None:
            tiles.append({"key": "tile.funded", "value": f["pct"], "pct": True, "as_of": f["x"], "year": True,
                          "source": "OCHA FTS via HDX HAPI"})
    return tiles


def crisis(db: Session, code: str, lang: str) -> dict:
    c = conflicts.get(code)
    d = {"conflict": c, "violence": violence_monthly(db, code), "regions": violence_regions(db, code),
         "food": ipc(db, code), "displacement": idps(db, code), "refugees": refugees(db, code),
         "needs": needs(db, code), "funding": funding(db, code), "freshness": freshness(db, code),
         "reports": documents(db, code, "reliefweb"), "parliament": documents(db, code, "bundestag_dip", 6),
         "briefs": briefs(db, code, lang)}
    d["casualties"] = {a: casualties(db, a) for a in ("Gaza", "Westjordanland")} if code == "GAZA" else {}
    d["tiles"] = headline(db, code, d["violence"], d["casualties"].get("Gaza"), d["food"], d["displacement"],
                          d["needs"], d["funding"])
    return d


def overview(db: Session, lang: str) -> list:
    out = []
    for code in conflicts.by_watchlist(conflicts.enabled_codes()):
        v = violence_monthly(db, code, months=24)
        cas = casualties(db, "Gaza") if code == "GAZA" else None
        food, disp = ipc(db, code), idps(db, code)
        b = briefs(db, code, lang, limit=1)
        out.append({"conflict": conflicts.get(code), "violence": v,
                    "tiles": headline(db, code, v, cas, food, disp, needs(db, code), funding(db, code))[:4],
                    "brief": b[0] if b else None})
    return out


def export_rows(db: Session, code: str) -> list:
    """Alle Kennzahlen eines Konflikts fuer den CSV-Download. ACLED-Zahlen bleiben aussen vor (Lizenz):
    sie gibt es direkt bei HDX bzw. ACLED."""
    from app.models import HumanitarianIndicator as H
    stmt = (select(H).where(H.conflict == code, H.dataset.notin_(("conflict-events", "conflict-events-adm2")))
            .order_by(H.dataset, H.indicator, H.admin1, H.period_start))
    return list(db.scalars(stmt))
