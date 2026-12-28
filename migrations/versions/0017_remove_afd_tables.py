"""Remove leftovers of the AfD-Monitor: tables for programmes, persons, changelog, demos,
abgeordnetenwatch, Meta ad library, OParl and the analysis caches.

Revision ID: 0017_remove_afd_tables
Revises: 0016_conflict_monitor

Not reversible: the data is deleted. Back it up first if it is still needed:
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
    # The link YouTube -> person goes away (DROP COLUMN also removes the foreign key)
    op.execute("ALTER TABLE youtube_videos DROP COLUMN IF EXISTS person_id")
    op.execute("ALTER TABLE youtube_channels DROP COLUMN IF EXISTS person_id")
    op.execute("DROP TABLE IF EXISTS persons CASCADE")
    for t in TABLES:   # fixed names from above
        # nosemgrep: sqlalchemy-execute-raw-query, formatted-sql-query
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")


def downgrade():
    raise RuntimeError("0017 deletes data and is not reversible; restore the database from the backup.")
