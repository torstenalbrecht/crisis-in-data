"""Category 'Umfeld-Medium': posts.category, monitored_channels.category

Revision ID: 0013_umfeld_category
Revises: 0012_health_stats

IMPORTANT: run BEFORE restarting the app (the app reads the new columns on every post query):
  docker compose run --rm app alembic upgrade head
"""
import sqlalchemy as sa
from alembic import op

revision = "0013_umfeld_category"
down_revision = "0012_health_stats"
branch_labels = None
depends_on = None


def upgrade():
    # nullable without a default: in PostgreSQL without rewriting the table (fast, even with a large posts table)
    op.add_column("posts", sa.Column("category", sa.String(16), nullable=True))
    op.add_column("monitored_channels",
                  sa.Column("category", sa.String(16), nullable=False, server_default="partei"))


def downgrade():
    op.drop_column("monitored_channels", "category")
    op.drop_column("posts", "category")
