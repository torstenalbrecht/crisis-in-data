"""Datenmodell von Crisis in Data.

- humanitarian_indicators: alle Kennzahlen (HDX HAPI, Opferzahlen Gaza/Westjordanland), ein Wert je
  Konflikt/Datensatz/Kennzahl/Gebiet/Zeitraum.
- conflict_events: ACLED-Einzelereignisse (nur, wenn ein ACLED-API-Zugang besteht; dann gibt es die Karte).
- posts: Berichte (ReliefWeb) und Bundestagsdokumente (DIP) als Linklisten.
- briefs: woechentliche KI-Einordnung je Konflikt und Sprache.
- disasters: wetter- und klimabedingte Katastrophen weltweit (ReliefWeb) fuer die Klima-Seite.
  Die globalen Klima-Messreihen stehen in humanitarian_indicators (conflict = "KLIMA").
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
    """Bericht oder Dokument mit Link (source: reliefweb | bundestag_dip)."""
    __tablename__ = "posts"
    __table_args__ = (
        UniqueConstraint("content_hash", name="uq_posts_content_hash"),
        Index("ix_posts_source_published", "source", "published_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(256))
    channel_or_account: Mapped[str] = mapped_column(String(256))
    bundesland: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)   # Konflikt-Kuerzel (historischer Name)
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
    """Kleiner Schluessel/Wert-Speicher fuer Betriebszustand (z. B. zuletzt gemeldete Probleme)."""
    __tablename__ = "app_state"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class PageviewDaily(Base):
    """Eigene, datenschutzfreundliche Reichweitenmessung: nur Tageszaehler, keine Personen-/Geraetedaten.

    path '*' = Gesamtwerte der Seite. channel: web | onion | bot.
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
    """Tageszaehler je Herkunfts-Domain (nur Domain, nie die volle URL)."""
    __tablename__ = "referrer_daily"
    __table_args__ = (UniqueConstraint("day", "domain", name="uq_referrer_daily"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    domain: Mapped[str] = mapped_column(String(100))
    views: Mapped[int] = mapped_column(Integer, default=0)


# ── Konfliktmonitor: Ereignisdaten (ACLED) und humanitaere Kennzahlen (HDX HAPI) ─────────────

class ConflictEvent(Base):
    """Einzelnes Konfliktereignis aus ACLED (Kampfhandlung, Luftangriff, Gewalt gegen Zivilisten ...).

    Gespeichert werden nur die Felder, die fuer die Karte gebraucht werden. ACLED-Lizenz:
    Daten nicht roh weiterverbreiten, auf der Seite nur aggregiert bzw. mit Quellenangabe zeigen.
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
    acled_timestamp: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # letzte Aenderung bei ACLED
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class HumanitarianIndicator(Base):
    """Humanitaere Kennzahl (HDX HAPI): IPC-Phasen, Binnenvertriebene, Menschen in Not, Gefluechtete.

    Ein Wert je Konflikt, Datensatz, Kennzahl, Teilgebiet und Bezugszeitraum. admin1 = "" bedeutet
    landesweit (kein NULL, damit die Eindeutigkeit auch in Postgres greift).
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
    indicator: Mapped[str] = mapped_column(String(256))                     # z. B. "IPC Phase 5 (aktuell)"
    admin1: Mapped[str] = mapped_column(String(256), default="", server_default="")
    value: Mapped[Optional[float]] = mapped_column(nullable=True)
    unit: Mapped[str] = mapped_column(String(32), default="Personen")
    period_start: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    period_end: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(128))
    source_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class Brief(Base):
    """Woechentliche Einordnung der Zahlen je Konflikt (KI-generiert, gekennzeichnet)."""
    __tablename__ = "briefs"
    __table_args__ = (UniqueConstraint("conflict", "week_start", "lang", name="uq_brief"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conflict: Mapped[str] = mapped_column(String(32))
    week_start: Mapped[date] = mapped_column(Date)          # Montag der Woche, fuer die geschrieben wurde
    lang: Mapped[str] = mapped_column(String(8))
    text: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(64), default="")
    facts: Mapped[Optional[str]] = mapped_column(Text, nullable=True)   # die uebergebenen Zahlen (JSON), zur Nachpruefung
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)


class Disaster(Base):
    """Wetter- bzw. klimabedingte Katastrophe aus ReliefWeb (Flut, Duerre, Sturm, Hitze, Waldbrand, Kaelte).

    Ein Eintrag je ReliefWeb-Katastrophe; Ort ist der Mittelpunkt des hauptbetroffenen Landes.
    """
    __tablename__ = "disasters"
    __table_args__ = (Index("ix_disasters_event_date", "event_date"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)          # ReliefWeb-ID
    name: Mapped[str] = mapped_column(String(512))
    glide: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    category: Mapped[str] = mapped_column(String(16))                       # flood | storm | drought | heat | fire | cold
    types: Mapped[str] = mapped_column(String(256))                         # ReliefWeb-Typen, kommagetrennt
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
    """Bericht zu einem Ort (/ort/...): KI-Text aus dem Faktenblatt des Ortes, je Sprache.

    place_key = "ISO3[/Gebiet[/Kreis]]". Entsteht woechentlich per Batch (app/pipeline/place_reports.py), und nur,
    wenn sich das Faktenblatt seit dem letzten Bericht geaendert hat.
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
    facts_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)    # place_facts.id, aus dem er entstand


class PlaceFacts(Base):
    """Faktenblatt eines Ortes: alle Zahlen der Ortsseite mit Quelle und Zeitraum, als JSON.

    Eine neue Zeile entsteht nur, wenn sich die Zahlen geaendert haben (gleicher hash = gleiche Zahlen);
    valid_from ist dann der "Stand". checked_at haelt fest, wann der Datenlauf das Blatt zuletzt bestaetigt hat.
    So bleibt jede fruehere Fassung abrufbar (/api/v1/ort/.../verlauf).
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
