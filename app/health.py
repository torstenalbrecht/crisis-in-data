"""Are the data sources still running? Checks when each source last delivered successfully.

- HDX HAPI and casualty figures: time of the last retrieval (collected_at is renewed on every upsert).
- ReliefWeb and Bundestag: when the last NEW entry arrived (quiet weeks at the Bundestag are normal).
- Analysis: when the last weekly analysis was written.

Changes in state (new problem, resolved, daily for a lasting problem) go via app/notify.py
to ntfy, Telegram or Signal. Called by a timer: python -m app.health
"""
import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

OK, WARN, STALE, UNKNOWN = "ok", "warn", "stale", "unknown"
STATE_KEY = "health:problems"
REMIND_AFTER = timedelta(hours=24)


@dataclass
class Stage:
    key: str
    label: str
    status: str
    last_at: Optional[datetime]
    detail: str = ""


@dataclass
class Report:
    generated_at: datetime
    stages: list

    @property
    def problems(self) -> list:
        return [s.key for s in self.stages if s.status in (WARN, STALE)]


def _aware(v):
    if v is None:
        return None
    return v if v.tzinfo else v.replace(tzinfo=timezone.utc)


def humanize(ts: Optional[datetime], now: datetime) -> str:
    if ts is None:
        return "never"
    h = (now - ts).total_seconds() / 3600
    if h < 1:
        return "less than 1 hour ago"
    if h < 48:
        return f"{h:.0f} hours ago"
    return f"{h / 24:.0f} days ago"


def age_status(ts: Optional[datetime], now: datetime, warn_h: float, stale_h: float) -> str:
    if ts is None:
        return UNKNOWN
    h = (now - ts).total_seconds() / 3600
    return STALE if h >= stale_h else WARN if h >= warn_h else OK


def _q(db: Session, fn: Callable):
    try:
        return _aware(fn())
    except Exception:
        db.rollback()
        logger.exception("Health query failed")
        return None


def build_report(db: Session, now: Optional[datetime] = None) -> Report:
    from app.models import Brief, Disaster, HumanitarianIndicator as H, Post
    now = now or datetime.now(timezone.utc)
    hapi_sets = ("conflict-events", "food-security", "idps", "humanitarian-needs", "refugees", "funding")
    checks = [
        ("hapi", "HDX HAPI (violence, hunger, displacement, funding)", 36, 96,
         lambda: db.scalar(select(func.max(H.collected_at)).where(H.dataset.in_(hapi_sets)))),
        ("casualties", "Casualty figures Gaza/West Bank", 36, 96,
         lambda: db.scalar(select(func.max(H.collected_at)).where(H.dataset == "casualties"))),
        ("reliefweb", "ReliefWeb (new report)", 48, 24 * 5,
         lambda: db.scalar(select(func.max(Post.collected_at)).where(Post.source == "reliefweb"))),
        ("dip", "Bundestag DIP (new document)", 24 * 10, 24 * 30,
         lambda: db.scalar(select(func.max(Post.collected_at)).where(Post.source == "bundestag_dip"))),
        ("climate", "Climate series (NASA, Copernicus, NOAA, NSIDC)", 36, 96,
         lambda: db.scalar(select(func.max(H.collected_at)).where(H.conflict == "KLIMA",
                                                                   H.dataset.in_(("temperature", "temperature-era5", "co2",
                                                                                   "sea-ice"))))),
        ("disasters", "Disasters (ReliefWeb)", 48, 24 * 5,
         lambda: db.scalar(select(func.max(Disaster.collected_at)))),
        ("brief", "Weekly analysis", 24 * 8, 24 * 15,
         lambda: db.scalar(select(func.max(Brief.created_at)))),
    ]
    from app import climate
    from app.config import get_settings
    if not climate.enabled():
        checks = [c for c in checks if c[0] not in ("climate", "disasters")]
    if not get_settings().ai_texts:
        checks = [c for c in checks if c[0] != "brief"]
    stages = []
    for key, label, warn_h, stale_h, fn in checks:
        last = _q(db, fn)
        stages.append(Stage(key, label, age_status(last, now, warn_h, stale_h), last, humanize(last, now)))
    return Report(now, stages)


def _load_state(db: Session) -> dict:
    from app.models import AppState
    row = db.get(AppState, STATE_KEY)
    try:
        return json.loads(row.value) if row else {}
    except ValueError:
        return {}


def _save_state(db: Session, state: dict) -> None:
    from app.models import AppState
    row = db.get(AppState, STATE_KEY)
    payload = json.dumps(state)
    if row:
        row.value, row.updated_at = payload, datetime.now(timezone.utc)
    else:
        db.add(AppState(key=STATE_KEY, value=payload, updated_at=datetime.now(timezone.utc)))
    db.commit()


def decide_notification(problems: list, state: dict, now: datetime):
    """("new"|"remind"|"resolved"|None, new state). Only reports on a change or once a day."""
    prev, cur = set(state.get("keys", [])), set(problems)
    last_sent = state.get("notified_at")
    last_sent = datetime.fromisoformat(last_sent) if last_sent else None
    if cur - prev:
        return "new", {"keys": sorted(cur), "notified_at": now.isoformat()}
    if prev and not cur:
        return "resolved", {"keys": [], "notified_at": now.isoformat()}
    if cur and (last_sent is None or now - last_sent >= REMIND_AFTER):
        return "remind", {"keys": sorted(cur), "notified_at": now.isoformat()}
    return None, {"keys": sorted(cur), "notified_at": state.get("notified_at")}


def format_message(kind: str, rep: Report) -> str:
    head = {"new": "Data sources: new problem", "remind": "Data sources: problem persists",
            "resolved": "Data sources: everything is fine again"}[kind]
    lines = [head] + [f"{'DOWN' if s.status == STALE else 'delayed'}: {s.label} (last {s.detail})"
                      for s in rep.stages if s.status in (WARN, STALE) and kind != "resolved"]
    return "\n".join(lines)[:1500]


def send_notification(title: str, message: str) -> bool:
    from app import notify
    return notify.send(title, message)


def run_check(db: Session, notify: bool = True, now: Optional[datetime] = None, sender=send_notification) -> Report:
    now = now or datetime.now(timezone.utc)
    rep = build_report(db, now)
    kind, new_state = decide_notification(rep.problems, _load_state(db), now)
    if kind and notify and not sender("Crisis in Data", format_message(kind, rep)):
        return rep          # sending failed: don't update the state, the next run tries again
    _save_state(db, new_state)
    return rep


if __name__ == "__main__":
    import argparse
    from app.db import SessionLocal
    ap = argparse.ArgumentParser(description="Check the data sources and report changes")
    ap.add_argument("--no-notify", action="store_true", help="only print, send nothing")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    with SessionLocal() as s:
        r = run_check(s, notify=not a.no_notify)
    for st in r.stages:
        print(f"{st.status:8} {st.label:50} {st.detail}")
