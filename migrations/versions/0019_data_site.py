"""Change to the data site: remove the social media, narrative and situation summary tables, create the
weekly analysis (briefs).

Revision ID: 0019_data_site
Revises: 0018_summary_translations

Not reversible: channels, posts from social media/RSS, reactions, coordination, situation summaries and
their translations are deleted. Indicators (humanitarian_indicators), ACLED events and the
reports from ReliefWeb and Bundestag stay. Back up first: ./deploy/backup-db.sh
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
    for t in TABLES:   # fixed names from above
        # nosemgrep: sqlalchemy-execute-raw-query, formatted-sql-query
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
    op.execute("DELETE FROM posts WHERE source NOT IN ('reliefweb', 'bundestag_dip')")
    op.execute("DROP INDEX IF EXISTS ix_posts_fulltext")
    for col in POST_COLUMNS:
        # nosemgrep: sqlalchemy-execute-raw-query, formatted-sql-query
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
    raise RuntimeError("0019 deletes data and is not reversible; restore the database from the backup.")
