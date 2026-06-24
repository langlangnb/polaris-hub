"""add pool ranking snapshots

Revision ID: 0005_add_pool_ranking_snapshots
Revises: 0004_add_pool_dispatch_weights
Create Date: 2026-06-24 16:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0005_add_pool_ranking_snapshots"
down_revision = "0004_add_pool_dispatch_weights"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("recent_usage_json", sa.JSON(), nullable=True),
    )

    op.create_table(
        "pool_ranking_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pool_db_source_id", sa.Integer(), sa.ForeignKey("pool_db_sources.id"), nullable=False),
        sa.Column(
            "pool_account_snapshot_id",
            sa.Integer(),
            sa.ForeignKey("pool_account_snapshots.id"),
            nullable=False,
        ),
        sa.Column("window_hours", sa.Integer(), nullable=False),
        sa.Column("avg_first_token_ms_10", sa.Numeric(18, 6), nullable=True),
        sa.Column("max_first_token_ms_10", sa.Integer(), nullable=True),
        sa.Column("slow_over_20s_count_10", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latest_first_token_ms", sa.Integer(), nullable=True),
        sa.Column("latest_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recent_first_token_values_json", sa.JSON(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "pool_account_snapshot_id",
            "window_hours",
            name="uq_pool_ranking_snapshots_account_window",
        ),
    )


def downgrade() -> None:
    op.drop_table("pool_ranking_snapshots")
    op.drop_column("pool_account_metric_snapshots", "recent_usage_json")
