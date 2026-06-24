"""persist source balance cache

Revision ID: 0002_persist_source_balance_cache
Revises: 0001_initial_schema
Create Date: 2026-06-22 22:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0002_persist_source_balance_cache"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("data_sources", sa.Column("cached_balance_amount", sa.Numeric(18, 6), nullable=True))
    op.add_column("data_sources", sa.Column("cached_balance_unit", sa.String(length=30), nullable=True))
    op.add_column("data_sources", sa.Column("cached_balance_raw", sa.Numeric(18, 6), nullable=True))
    op.add_column("data_sources", sa.Column("cached_balance_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("data_sources", "cached_balance_updated_at")
    op.drop_column("data_sources", "cached_balance_raw")
    op.drop_column("data_sources", "cached_balance_unit")
    op.drop_column("data_sources", "cached_balance_amount")
