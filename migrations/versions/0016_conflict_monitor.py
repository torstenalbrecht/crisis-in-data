"""Konfliktmonitor: Ereignisse (ACLED) und humanitaere Kennzahlen (HDX HAPI)

Revision ID: 0016_conflict_monitor
Revises: 0015_aw_meta_oparl

Die Spalte ``bundesland`` (posts, daily_summaries, monitored_channels) bleibt bestehen und nimmt
ab jetzt das Konflikt-Kuerzel auf (GAZA, SUDAN; siehe app/conflicts.py).

VOR dem Neustart der App ausfuehren:
  docker compose run --rm app alembic upgrade head
"""
import sqlalchemy as sa
from alembic import op

revision = "0016_conflict_monitor"
down_revision = "0015_aw_meta_oparl"
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)


def upgrade():
    op.create_table(
        "conflict_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("conflict", sa.String(32), nullable=False),
        sa.Column("event_date", sa.Date, nullable=False),
        sa.Column("disorder_type", sa.String(64)),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("sub_event_type", sa.String(128)),
        sa.Column("actor1", sa.String(256)),
        sa.Column("actor2", sa.String(256)),
        sa.Column("civilian_targeting", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("country", sa.String(64)),
        sa.Column("admin1", sa.String(128)),
        sa.Column("admin2", sa.String(128)),
        sa.Column("location", sa.String(256)),
        sa.Column("latitude", sa.Float),
        sa.Column("longitude", sa.Float),
        sa.Column("geo_precision", sa.Integer),
        sa.Column("fatalities", sa.Integer, nullable=False, server_default="0"),
        sa.Column("notes", sa.Text),
        sa.Column("source", sa.Text),
        sa.Column("acled_timestamp", sa.Integer),
        sa.Column("collected_at", TS, server_default=sa.func.now()),
    )
    op.create_index("ix_conflict_events_conflict_date", "conflict_events", ["conflict", "event_date"])

    op.create_table(
        "humanitarian_indicators",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("conflict", sa.String(32), nullable=False),
        sa.Column("dataset", sa.String(64), nullable=False),
        sa.Column("indicator", sa.String(256), nullable=False),
        sa.Column("admin1", sa.String(256), nullable=False, server_default=""),
        sa.Column("value", sa.Float),
        sa.Column("unit", sa.String(32), nullable=False, server_default="Personen"),
        sa.Column("period_start", sa.Date),
        sa.Column("period_end", sa.Date),
        sa.Column("source", sa.String(128), nullable=False),
        sa.Column("source_url", sa.String(1024)),
        sa.Column("collected_at", TS, server_default=sa.func.now()),
        sa.UniqueConstraint("conflict", "dataset", "indicator", "admin1", "period_start",
                            name="uq_humanitarian_indicator"),
    )
    op.create_index("ix_humanitarian_indicators_conflict_dataset", "humanitarian_indicators",
                    ["conflict", "dataset"])


def downgrade():
    op.drop_index("ix_humanitarian_indicators_conflict_dataset", table_name="humanitarian_indicators")
    op.drop_table("humanitarian_indicators")
    op.drop_index("ix_conflict_events_conflict_date", table_name="conflict_events")
    op.drop_table("conflict_events")
