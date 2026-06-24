"""add pool dispatch tables

Revision ID: 0003_add_pool_dispatch_tables
Revises: 0002_persist_source_balance_cache
Create Date: 2026-06-23 13:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0003_add_pool_dispatch_tables"
down_revision = "0002_persist_source_balance_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pool_db_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("platform", sa.String(length=30), nullable=False, server_default="sub2api_db"),
        sa.Column("host", sa.String(length=255), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False, server_default="5432"),
        sa.Column("dbname", sa.String(length=120), nullable=False),
        sa.Column("username", sa.String(length=120), nullable=False),
        sa.Column("password_encrypted", sa.Text(), nullable=False),
        sa.Column("sslmode", sa.String(length=20), nullable=False, server_default="disable"),
        sa.Column("connect_timeout_seconds", sa.Integer(), nullable=False, server_default="8"),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("health_status", sa.String(length=20), nullable=False, server_default="healthy"),
        sa.Column("last_connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "pool_account_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pool_db_source_id", sa.Integer(), sa.ForeignKey("pool_db_sources.id"), nullable=False),
        sa.Column("remote_account_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("platform", sa.String(length=50), nullable=False),
        sa.Column("type", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("schedulable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("rate_multiplier", sa.Numeric(18, 6), nullable=False, server_default="1"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("concurrency", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("load_factor", sa.Integer(), nullable=True),
        sa.Column("group_names_json", sa.JSON(), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rate_limited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rate_limit_reset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("overload_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("temp_unschedulable_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("temp_unschedulable_reason", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("raw_payload_json", sa.JSON(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "pool_db_source_id",
            "remote_account_id",
            name="uq_pool_account_snapshots_source_remote_account_id",
        ),
    )

    op.create_table(
        "pool_account_metric_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "pool_account_snapshot_id",
            sa.Integer(),
            sa.ForeignKey("pool_account_snapshots.id"),
            nullable=False,
        ),
        sa.Column("avg_first_token_ms_10", sa.Numeric(18, 6), nullable=True),
        sa.Column("max_first_token_ms_10", sa.Integer(), nullable=True),
        sa.Column("slow_over_20s_count_10", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latest_first_token_ms", sa.Integer(), nullable=True),
        sa.Column("latest_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("recent_first_token_values_json", sa.JSON(), nullable=True),
        sa.Column("usage_count_1d", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("actual_cost_1d", sa.Numeric(18, 6), nullable=False, server_default="0"),
        sa.Column("actual_cost_7d", sa.Numeric(18, 6), nullable=False, server_default="0"),
        sa.Column("capacity_status", sa.String(length=30), nullable=False, server_default="healthy"),
        sa.Column("circuit_status", sa.String(length=30), nullable=False, server_default="open"),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "pool_account_snapshot_id",
            name="uq_pool_account_metric_snapshots_account_id",
        ),
    )

    op.create_table(
        "pool_dispatch_policies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pool_db_source_id", sa.Integer(), sa.ForeignKey("pool_db_sources.id"), nullable=True),
        sa.Column(
            "pool_account_snapshot_id",
            sa.Integer(),
            sa.ForeignKey("pool_account_snapshots.id"),
            nullable=True,
        ),
        sa.Column("auto_circuit_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("recover_after_minutes", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("slow_alert_threshold_ms", sa.Integer(), nullable=False, server_default="20000"),
        sa.Column("slow_alert_count_threshold", sa.Integer(), nullable=False, server_default="4"),
        sa.Column("circuit_threshold_ms", sa.Integer(), nullable=False, server_default="50000"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "pool_dispatch_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("pool_db_source_id", sa.Integer(), sa.ForeignKey("pool_db_sources.id"), nullable=False),
        sa.Column(
            "pool_account_snapshot_id",
            sa.Integer(),
            sa.ForeignKey("pool_account_snapshots.id"),
            nullable=True,
        ),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="success"),
        sa.Column("actor", sa.String(length=120), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("before_value_json", sa.JSON(), nullable=True),
        sa.Column("after_value_json", sa.JSON(), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=True),
        sa.Column("happened_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("pool_dispatch_events")
    op.drop_table("pool_dispatch_policies")
    op.drop_table("pool_account_metric_snapshots")
    op.drop_table("pool_account_snapshots")
    op.drop_table("pool_db_sources")
