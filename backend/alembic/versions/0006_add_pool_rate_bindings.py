"""add pool rate bindings

Revision ID: 0006_add_pool_rate_bindings
Revises: 0005_add_pool_ranking_snapshots
Create Date: 2026-06-26 06:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0006_add_pool_rate_bindings"
down_revision = "0005_add_pool_ranking_snapshots"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pool_rate_bindings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("upstream_data_source_id", sa.Integer(), sa.ForeignKey("data_sources.id"), nullable=False),
        sa.Column("upstream_group_key", sa.String(length=220), nullable=False),
        sa.Column("upstream_group_external_id", sa.String(length=120), nullable=True),
        sa.Column("upstream_group_name", sa.String(length=150), nullable=False),
        sa.Column("upstream_group_desc", sa.Text(), nullable=True),
        sa.Column("upstream_platform_name", sa.String(length=50), nullable=True),
        sa.Column("pool_db_source_id", sa.Integer(), sa.ForeignKey("pool_db_sources.id"), nullable=False),
        sa.Column("pool_account_snapshot_id", sa.Integer(), sa.ForeignKey("pool_account_snapshots.id"), nullable=False),
        sa.Column("multiplier_factor", sa.Numeric(18, 6), nullable=False, server_default="1"),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_applied_rate", sa.Numeric(18, 6), nullable=True),
        sa.Column("last_applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "upstream_data_source_id",
            "upstream_group_key",
            name="uq_pool_rate_bindings_upstream_group",
        ),
        sa.UniqueConstraint(
            "pool_account_snapshot_id",
            name="uq_pool_rate_bindings_account_snapshot",
        ),
    )


def downgrade() -> None:
    op.drop_table("pool_rate_bindings")
