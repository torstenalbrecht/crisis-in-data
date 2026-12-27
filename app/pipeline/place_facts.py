"""Create the fact sheets of all places (runs at the end of the daily data run, stage "places").

The fact sheet (app.places.factsheet) is created for every place in app/places.py. If it has not changed compared
with the last version, only checked_at is updated; otherwise a new version is added whose
valid_from is the new "as of" date. Earlier versions are kept.

    python -m app.pipeline.place_facts
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def digest(sheet: dict) -> str:
    return hashlib.sha256(json.dumps(sheet, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def latest(db: Session, key: str):
    from app.models import PlaceFacts
    return db.scalar(select(PlaceFacts).where(PlaceFacts.place_key == key)
                     .order_by(PlaceFacts.valid_from.desc(), PlaceFacts.id.desc()).limit(1))


def refresh(db: Session, now: datetime | None = None) -> dict:
    from app import places
    from app.models import PlaceFacts
    now = now or datetime.now(timezone.utc)
    # latest version per place in one go (instead of one query per place)
    newest = select(PlaceFacts.place_key, func.max(PlaceFacts.id).label("id")).group_by(PlaceFacts.place_key).subquery()
    current = {f.place_key: f for f in db.scalars(select(PlaceFacts).join(newest, PlaceFacts.id == newest.c.id))}
    stats = {"new": 0, "changed": 0, "unchanged": 0, "empty": 0}
    for p in places.index(db, refresh=True):
        sheet = places.factsheet(p, places.page(db, p, "de"))
        if not sheet["indicators"]:
            stats["empty"] += 1
            continue
        h = digest(sheet)
        old = current.get(p.key)
        if old is not None and old.hash == h:
            old.checked_at = now
            stats["unchanged"] += 1
            continue
        db.add(PlaceFacts(place_key=p.key[:600], level=p.level, iso3=p.iso3, facts=json.dumps(sheet, ensure_ascii=False),
                          hash=h, valid_from=now, checked_at=now))
        stats["changed" if old is not None else "new"] += 1
    db.commit()
    logger.info("Fact sheets: %d new, %d changed, %d unchanged, %d without figures", stats["new"],
                stats["changed"], stats["unchanged"], stats["empty"])
    return stats


if __name__ == "__main__":
    from app.db import SessionLocal
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    with SessionLocal() as s:
        refresh(s)
