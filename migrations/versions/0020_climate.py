"""Klimakrise: Tabelle disasters (ReliefWeb-Katastrophen fuer die Klima-Seite).

Die globalen Messreihen (Temperatur, CO2, Meereis) brauchen keine neue Tabelle: Sie stehen in
humanitarian_indicators mit conflict = "KLIMA".

Revision ID: 0020_climate
Revises: 0019_data_site
"""
import sqlalchemy as sa
from alembic import op

revision = "0020_climate"
down_revision = "0019_data_site"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "disasters",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(512), nullable=False),
        sa.Column("glide", sa.String(64), nullable=True),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("types", sa.String(256), nullable=False),
        sa.Column("status", sa.String(16), nullable=True),
        sa.Column("event_date", sa.Date, nullable=False),
        sa.Column("country", sa.String(128), nullable=True),
        sa.Column("iso3", sa.String(3), nullable=True),
        sa.Column("countries", sa.String(1024), nullable=True),
        sa.Column("latitude", sa.Float, nullable=True),
        sa.Column("longitude", sa.Float, nullable=True),
        sa.Column("url", sa.String(1024), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_disasters_event_date", "disasters", ["event_date"])


def downgrade():
    op.drop_index("ix_disasters_event_date", table_name="disasters")
    op.drop_table("disasters")
