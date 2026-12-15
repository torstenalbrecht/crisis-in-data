"""Orte als Datenbasis: Faktenblaetter je Ort mit Stand (place_facts), Bericht verweist auf sein Faktenblatt.

Revision ID: 0022_place_facts
Revises: 0021_place_reports
"""
import sqlalchemy as sa
from alembic import op

revision = "0022_place_facts"
down_revision = "0021_place_reports"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "place_facts",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("place_key", sa.String(600), nullable=False),
        sa.Column("level", sa.Integer, nullable=False),
        sa.Column("iso3", sa.String(3), nullable=False),
        sa.Column("facts", sa.Text, nullable=False),
        sa.Column("hash", sa.String(64), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_place_facts_key_valid", "place_facts", ["place_key", "valid_from"])
    op.add_column("place_reports", sa.Column("facts_id", sa.Integer, nullable=True))
    # Berichte auf Knopfdruck aus der ersten Fassung haben kein Faktenblatt: verwerfen, sie entstehen neu
    op.execute("DELETE FROM place_reports")


def downgrade():
    op.drop_column("place_reports", "facts_id")
    op.drop_index("ix_place_facts_key_valid", table_name="place_facts")
    op.drop_table("place_facts")
