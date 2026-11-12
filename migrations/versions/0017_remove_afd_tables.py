"""Altlasten des AfD-Monitors entfernen: Tabellen fuer Programme, Personen, Changelog, Demos,
abgeordnetenwatch, Meta-Werbebibliothek, OParl und die Analyse-Caches.

Revision ID: 0017_remove_afd_tables
Revises: 0016_conflict_monitor

Nicht umkehrbar: die Daten werden geloescht. Vorher sichern, falls sie noch gebraucht werden:
  pg_dump -t 'aw_*' -t meta_ads -t council_papers ... > afd_altdaten.sql
"""
from alembic import op

revision = "0017_remove_afd_tables"
down_revision = "0016_conflict_monitor"
branch_labels = None
depends_on = None

TABLES = (
    "program_versions", "program_documents",
    "changelog_entries", "demonstrations",
    "aw_votes", "aw_polls", "aw_mandates", "aw_sidejobs",
    "meta_ads", "council_papers",
    "anfragen_analyse_cache", "cross_partei_cache",
)


def upgrade():
    # Verknuepfung YouTube -> Person faellt weg (DROP COLUMN entfernt auch den Fremdschluessel)
    op.execute("ALTER TABLE youtube_videos DROP COLUMN IF EXISTS person_id")
    op.execute("ALTER TABLE youtube_channels DROP COLUMN IF EXISTS person_id")
    op.execute("DROP TABLE IF EXISTS persons CASCADE")
    for t in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")


def downgrade():
    raise RuntimeError("0017 loescht Daten und ist nicht umkehrbar; Datenbank aus der Sicherung wiederherstellen.")
