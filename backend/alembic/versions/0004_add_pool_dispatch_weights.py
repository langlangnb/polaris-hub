"""add pool dispatch weights

Revision ID: 0004_add_pool_dispatch_weights
Revises: 0003_add_pool_dispatch_tables
Create Date: 2026-06-24 11:30:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0004_add_pool_dispatch_weights"
down_revision = "0003_add_pool_dispatch_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("speed_score", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("stability_score", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("capacity_score", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("cost_score", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("priority_score", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("maturity_score", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("dispatch_score", sa.Numeric(18, 6), nullable=True),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("dispatch_weight", sa.Numeric(18, 6), nullable=False, server_default="0"),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("is_dispatch_eligible", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column(
        "pool_account_metric_snapshots",
        sa.Column("dispatch_block_reason", sa.String(length=60), nullable=True),
    )

    op.add_column(
        "pool_dispatch_policies",
        sa.Column("speed_weight", sa.Numeric(18, 6), nullable=False, server_default="30"),
    )
    op.add_column(
        "pool_dispatch_policies",
        sa.Column("stability_weight", sa.Numeric(18, 6), nullable=False, server_default="25"),
    )
    op.add_column(
        "pool_dispatch_policies",
        sa.Column("capacity_weight", sa.Numeric(18, 6), nullable=False, server_default="20"),
    )
    op.add_column(
        "pool_dispatch_policies",
        sa.Column("cost_weight", sa.Numeric(18, 6), nullable=False, server_default="10"),
    )
    op.add_column(
        "pool_dispatch_policies",
        sa.Column("priority_weight", sa.Numeric(18, 6), nullable=False, server_default="10"),
    )
    op.add_column(
        "pool_dispatch_policies",
        sa.Column("maturity_weight", sa.Numeric(18, 6), nullable=False, server_default="5"),
    )
    op.add_column(
        "pool_dispatch_policies",
        sa.Column("manual_weight_bias", sa.Numeric(18, 6), nullable=False, server_default="1"),
    )
    op.add_column(
        "pool_dispatch_policies",
        sa.Column("is_weight_override_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("pool_dispatch_policies", "is_weight_override_enabled")
    op.drop_column("pool_dispatch_policies", "manual_weight_bias")
    op.drop_column("pool_dispatch_policies", "maturity_weight")
    op.drop_column("pool_dispatch_policies", "priority_weight")
    op.drop_column("pool_dispatch_policies", "cost_weight")
    op.drop_column("pool_dispatch_policies", "capacity_weight")
    op.drop_column("pool_dispatch_policies", "stability_weight")
    op.drop_column("pool_dispatch_policies", "speed_weight")

    op.drop_column("pool_account_metric_snapshots", "dispatch_block_reason")
    op.drop_column("pool_account_metric_snapshots", "is_dispatch_eligible")
    op.drop_column("pool_account_metric_snapshots", "dispatch_weight")
    op.drop_column("pool_account_metric_snapshots", "dispatch_score")
    op.drop_column("pool_account_metric_snapshots", "maturity_score")
    op.drop_column("pool_account_metric_snapshots", "priority_score")
    op.drop_column("pool_account_metric_snapshots", "cost_score")
    op.drop_column("pool_account_metric_snapshots", "capacity_score")
    op.drop_column("pool_account_metric_snapshots", "stability_score")
    op.drop_column("pool_account_metric_snapshots", "speed_score")
