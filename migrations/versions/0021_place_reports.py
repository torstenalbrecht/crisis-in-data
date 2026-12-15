"""Orte: Tabelle place_reports fuer den Bericht auf Knopfdruck (/ort/...).

Revision ID: 0021_place_reports
Revises: 0020_climate
"""
import sqlalchemy as sa
from alembic import op

revision = "0021_place_reports"
down_revision = "0020_climate"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "place_reports",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("place_key", sa.String(600), nullable=False),
        sa.Column("lang", sa.String(2), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("facts", sa.Text, nullable=True),
        sa.Column("model", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_place_reports_key_lang_created", "place_reports", ["place_key", "lang", "created_at"])


def downgrade():
    op.drop_index("ix_place_reports_key_lang_created", table_name="place_reports")
    op.drop_table("place_reports")
