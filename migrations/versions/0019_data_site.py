"""Umbau zur Datenseite: Social-Media-, Narrativ- und Lagebild-Tabellen entfernen, woechentliche
Einordnung (briefs) anlegen.

Revision ID: 0019_data_site
Revises: 0018_summary_translations

Nicht umkehrbar: Kanaele, Beitraege aus Social Media/RSS, Reaktionen, Koordination, Lagebilder und
ihre Uebersetzungen werden geloescht. Kennzahlen (humanitarian_indicators), ACLED-Ereignisse und die
Berichte von ReliefWeb und Bundestag bleiben. Vorher sichern: ./deploy/backup-db.sh
"""
import sqlalchemy as sa
from alembic import op

revision = "0019_data_site"
down_revision = "0018_summary_translations"
branch_labels = None
depends_on = None

TABLES = (
    "summary_translations", "summary_items", "daily_summaries",
    "post_reply_analyses", "post_reaction_snapshots", "post_reactions",
    "linked_resources", "post_archives", "post_faktenchecks", "faktenchecks",
    "coordination_clusters", "youtube_videos", "youtube_channels",
    "channel_stats", "monitored_channels", "candidate_sources",
)
POST_COLUMNS = ("agent_reviewed_at", "agent_relevant", "agent_note", "agent_steps_taken", "category")


def upgrade():
    for t in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
    op.execute("DELETE FROM posts WHERE source NOT IN ('reliefweb', 'bundestag_dip')")
    op.execute("DROP INDEX IF EXISTS ix_posts_fulltext")
    for col in POST_COLUMNS:
        op.execute(f"ALTER TABLE posts DROP COLUMN IF EXISTS {col}")
    op.execute("DELETE FROM app_state WHERE key NOT LIKE 'health:%'")

    op.create_table(
        "briefs",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("conflict", sa.String(32), nullable=False),
        sa.Column("week_start", sa.Date, nullable=False),
        sa.Column("lang", sa.String(8), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("model", sa.String(64), nullable=False, server_default=""),
        sa.Column("facts", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("conflict", "week_start", "lang", name="uq_brief"),
    )


def downgrade():
    raise RuntimeError("0019 loescht Daten und ist nicht umkehrbar; Datenbank aus der Sicherung wiederherstellen.")
