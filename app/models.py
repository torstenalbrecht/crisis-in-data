"""Data model of Crisis in Data.

- humanitarian_indicators: all key figures (HDX HAPI, casualty figures Gaza/West Bank), one value per
  conflict/dataset/indicator/area/period.
- conflict_events: single ACLED events (only if there is ACLED API access; then the map exists).
- posts: reports (ReliefWeb) and Bundestag documents (DIP) as link lists.
- briefs: weekly AI analysis per conflict and language.
- disasters: weather- and climate-related disasters worldwide (ReliefWeb) for the climate page.
  The global climate series are in humanitarian_indicators (conflict = "KLIMA").
"""
import hashlib
import uuid
from datetime import date, datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Post(Base):
    """Report or document with a link (source: reliefweb | bundestag_dip)."""
    __tablename__ = "posts"
    __table_args__ = (
        UniqueConstraint("content_hash", name="uq_posts_content_hash"),
        Index("ix_posts_source_published", "source", "published_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(256))
    channel_or_account: Mapped[str] = mapped_column(String(256))
    bundesland: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)   # conflict code (historical name)
    author_display_name: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    content_hash: Mapped[str] = mapped_column(String(64))
    matched_keywords: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    is_filtered_out: Mapped[bool] = mapped_column(Boolean, default=False)

    @staticmethod
    def make_content_hash(source: str, channel: str, text: str) -> str:
        raw = f"{source}:{channel}:{text.strip().lower()}"
        return hashlib.sha256(raw.encode()).hexdigest()


class AppState(Base):
    """Small key/value store for operating state (e.g. problems last reported)."""
    __tablename__ = "app_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class PageviewDaily(Base):
    """Own, privacy-friendly audience measurement: daily counters only, no personal/device data.

    path '*' = totals of the site. channel: web | onion | bot.
    """
    __tablename__ = "pageview_daily"
    __table_args__ = (UniqueConstraint("day", "path", "channel", name="uq_pageview_daily"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    path: Mapped[str] = mapped_column(String(160))
    channel: Mapped[str] = mapped_column(String(8))
    views: Mapped[int] = mapped_column(Integer, default=0)
    visitors: Mapped[int] = mapped_column(Integer, default=0)


class ReferrerDaily(Base):
    """Daily counters per referring domain (domain only, never the full URL)."""
    __tablename__ = "referrer_daily"
    __table_args__ = (UniqueConstraint("day", "domain", name="uq_referrer_daily"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    domain: Mapped[str] = mapped_column(String(100))
    views: Mapped[int] = mapped_column(Integer, default=0)


# ── Conflict monitor: event data (ACLED) and humanitarian indicators (HDX HAPI) ─────────────

class ConflictEvent(Base):
    """Single conflict event from ACLED (battle, air strike, violence against civilians ...).

    Only the fields needed for the map are stored. ACLED licence:
    don't redistribute raw data, show it on the site only aggregated and with attribution.
    """
    __tablename__ = "conflict_events"
    __table_args__ = (Index("ix_conflict_events_conflict_date", "conflict", "event_date"),)
    id: Mapped[str] = mapped_column(String(64), primary_key=True)            # ACLED event_id_cnty
    conflict: Mapped[str] = mapped_column(String(32))                       # GAZA | SUDAN
    event_date: Mapped[date] = mapped_column(Date)
    disorder_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64))
    sub_event_type: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    actor1: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    actor2: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    civilian_targeting: Mapped[bool] = mapped_column(Boolean, default=False)
    country: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    admin1: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    admin2: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    location: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    latitude: Mapped[Optional[float]] = mapped_column(nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(nullable=True)
    geo_precision: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fatalities: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    acled_timestamp: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # last change at ACLED
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class HumanitarianIndicator(Base):
    """Humanitarian indicator (HDX HAPI): IPC phases, internally displaced people, people in need, refugees.

    One value per conflict, dataset, indicator, subdivision and reference period. admin1 = "" means
    nationwide (not NULL, so that uniqueness also works in Postgres).
    """
    __tablename__ = "humanitarian_indicators"
    __table_args__ = (
        UniqueConstraint("conflict", "dataset", "indicator", "admin1", "period_start",
                         name="uq_humanitarian_indicator"),
        Index("ix_humanitarian_indicators_conflict_dataset", "conflict", "dataset"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conflict: Mapped[str] = mapped_column(String(32))
    dataset: Mapped[str] = mapped_column(String(64))                        # food-security | idps | ...
    indicator: Mapped[str] = mapped_column(String(256))                     # e.g. "IPC Phase 5 (current)"
    admin1: Mapped[str] = mapped_column(String(256), default="", server_default="")
    value: Mapped[Optional[float]] = mapped_column(nullable=True)
    unit: Mapped[str] = mapped_column(String(32), default="people", server_default="people")
    period_start: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    period_end: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(128))
    source_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class Brief(Base):
    """Weekly analysis of the figures per conflict (AI-generated, labelled)."""
    __tablename__ = "briefs"
    __table_args__ = (UniqueConstraint("conflict", "week_start", "lang", name="uq_brief"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conflict: Mapped[str] = mapped_column(String(32))
    week_start: Mapped[date] = mapped_column(Date)          # Monday of the week it was written for
    lang: Mapped[str] = mapped_column(String(8))
    text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(64), default="")
    facts: Mapped[Optional[str]] = mapped_column(Text, nullable=True)   # the figures passed on (JSON), for verification
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class Disaster(Base):
    """Weather- or climate-related disaster from ReliefWeb (flood, drought, storm, heat, wildfire, cold).

    One entry per ReliefWeb disaster; the location is the centre of the country most affected.
    """
    __tablename__ = "disasters"
    __table_args__ = (Index("ix_disasters_event_date", "event_date"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)          # ReliefWeb-ID
    name: Mapped[str] = mapped_column(String(512))
    glide: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    category: Mapped[str] = mapped_column(String(16))                       # flood | storm | drought | heat | fire | cold
    types: Mapped[str] = mapped_column(String(256))                         # ReliefWeb types, comma-separated
    status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # alert | current | past
    event_date: Mapped[date] = mapped_column(Date)
    country: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    iso3: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    countries: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    latitude: Mapped[Optional[float]] = mapped_column(nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(nullable=True)
    url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class PlaceReport(Base):
    """Report on a place (/ort/...): AI text from the place's fact sheet, per language.

    place_key = "ISO3[/area[/district]]". Written weekly by batch (app/pipeline/place_reports.py), and only
    if the fact sheet has changed since the last report.
    """
    __tablename__ = "place_reports"
    __table_args__ = (Index("ix_place_reports_key_lang_created", "place_key", "lang", "created_at"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    place_key: Mapped[str] = mapped_column(String(600))
    lang: Mapped[str] = mapped_column(String(2))
    text: Mapped[str] = mapped_column(Text)
    facts: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    facts_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)    # place_facts.id, it was written from


class PlaceFacts(Base):
    """Fact sheet of a place: all figures of the place page with source and period, as JSON.

    A new row is only created if the figures have changed (same hash = same figures);
    valid_from is then the "as of" date. checked_at records when the data run last confirmed the sheet.
    This keeps every earlier version available (/api/v1/ort/.../verlauf).
    """
    __tablename__ = "place_facts"
    __table_args__ = (Index("ix_place_facts_key_valid", "place_key", "valid_from"),)
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    place_key: Mapped[str] = mapped_column(String(600))
    level: Mapped[int] = mapped_column(Integer)
    iso3: Mapped[str] = mapped_column(String(3))
    facts: Mapped[str] = mapped_column(Text)
    hash: Mapped[str] = mapped_column(String(64))
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
