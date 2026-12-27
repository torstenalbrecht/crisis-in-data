"""Translations of the situation summaries (English version for conflictsindata.org/en)

Revision ID: 0018_summary_translations
Revises: 0017_remove_afd_tables
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018_summary_translations"
down_revision = "0017_remove_afd_tables"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "summary_translations",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("summary_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("daily_summaries.id", ondelete="CASCADE"), nullable=False),
        sa.Column("lang", sa.String(8), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("summary_id", "lang", name="uq_summary_translation"),
    )
    op.create_index("ix_summary_translations_summary_id", "summary_translations", ["summary_id"])


def downgrade():
    op.drop_index("ix_summary_translations_summary_id", table_name="summary_translations")
    op.drop_table("summary_translations")
