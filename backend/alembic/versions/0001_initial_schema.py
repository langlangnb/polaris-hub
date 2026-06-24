"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-06-21 16:00:00
"""

from alembic import op
import sqlalchemy as sa


revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_sources",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("source_kind", sa.String(length=20), nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=False),
        sa.Column("base_url", sa.String(length=255), nullable=False),
        sa.Column("login_path_override", sa.String(length=255), nullable=True),
        sa.Column("group_path_override", sa.String(length=255), nullable=True),
        sa.Column("timezone", sa.String(length=50), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("health_status", sa.String(length=20), nullable=False, server_default="healthy"),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "source_credentials",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("data_source_id", sa.Integer(), sa.ForeignKey("data_sources.id"), nullable=False, unique=True),
        sa.Column("username", sa.String(length=120), nullable=False),
        sa.Column("password_encrypted", sa.Text(), nullable=False),
        sa.Column("auth_mode", sa.String(length=20), nullable=False),
        sa.Column("auth_state_json", sa.JSON(), nullable=False),
        sa.Column("auth_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("extra_login_payload_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "customers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("data_source_id", sa.Integer(), sa.ForeignKey("data_sources.id"), nullable=False),
        sa.Column("external_user_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=120), nullable=True),
        sa.Column("role", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("balance", sa.Numeric(18, 6), nullable=False),
        sa.Column("total_recharged", sa.Numeric(18, 6), nullable=False),
        sa.Column("concurrency_limit", sa.Integer(), nullable=False),
        sa.Column("current_concurrency", sa.Integer(), nullable=False),
        sa.Column("allowed_groups_json", sa.JSON(), nullable=True),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("raw_payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "data_source_id",
            "external_user_id",
            name="uq_customers_data_source_external_user_id",
        ),
    )

    op.create_table(
        "customer_balance_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("balance", sa.Numeric(18, 6), nullable=False),
        sa.Column("total_recharged", sa.Numeric(18, 6), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "customer_usage_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("today_actual_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("total_actual_cost", sa.Numeric(18, 6), nullable=False),
        sa.Column("by_platform_json", sa.JSON(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "customer_balance_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("external_record_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=120), nullable=True),
        sa.Column("type", sa.String(length=50), nullable=False),
        sa.Column("value", sa.Numeric(18, 6), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("used_by", sa.Integer(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at_remote", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("raw_payload_json", sa.JSON(), nullable=False),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "customer_id",
            "external_record_id",
            name="uq_customer_balance_history_customer_external_record_id",
        ),
    )

    op.create_table(
        "tag_definitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=50), nullable=False, unique=True),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("color", sa.String(length=20), nullable=False),
        sa.Column("tag_source", sa.String(length=20), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "tag_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tag_definition_id", sa.Integer(), sa.ForeignKey("tag_definitions.id"), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("logic_json", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "customer_tag_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id"), nullable=False),
        sa.Column("tag_definition_id", sa.Integer(), sa.ForeignKey("tag_definitions.id"), nullable=False),
        sa.Column("assign_source", sa.String(length=20), nullable=False),
        sa.Column("evidence_json", sa.JSON(), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "alert_rules",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("target_scope_json", sa.JSON(), nullable=False),
        sa.Column("trigger_type", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("config_json", sa.JSON(), nullable=False),
        sa.Column("cooldown_minutes", sa.Integer(), nullable=False),
        sa.Column("channel_json", sa.JSON(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "alert_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("alert_rule_id", sa.Integer(), sa.ForeignKey("alert_rules.id"), nullable=False),
        sa.Column("entity_type", sa.String(length=30), nullable=False),
        sa.Column("entity_key", sa.String(length=120), nullable=False),
        sa.Column("dedupe_key", sa.String(length=160), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "group_rate_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("data_source_id", sa.Integer(), sa.ForeignKey("data_sources.id"), nullable=False),
        sa.Column("group_external_id", sa.String(length=120), nullable=True),
        sa.Column("group_name", sa.String(length=150), nullable=False),
        sa.Column("group_desc", sa.Text(), nullable=True),
        sa.Column("platform_name", sa.String(length=50), nullable=True),
        sa.Column("rate_multiplier", sa.Numeric(18, 6), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("raw_payload_json", sa.JSON(), nullable=False),
    )

    op.create_table(
        "sync_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("data_source_id", sa.Integer(), sa.ForeignKey("data_sources.id"), nullable=True),
        sa.Column("sync_type", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("request_meta_json", sa.JSON(), nullable=True),
        sa.Column("response_meta_json", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
    )

    op.bulk_insert(
        sa.table(
            "tag_definitions",
            sa.column("code", sa.String()),
            sa.column("name", sa.String()),
            sa.column("color", sa.String()),
            sa.column("tag_source", sa.String()),
            sa.column("is_enabled", sa.Boolean()),
        ),
        [
            {
                "code": "large_customer",
                "name": "大客户",
                "color": "danger",
                "tag_source": "system",
                "is_enabled": True,
            },
            {
                "code": "small_customer",
                "name": "小客户",
                "color": "info",
                "tag_source": "system",
                "is_enabled": True,
            },
            {
                "code": "transit_customer",
                "name": "中转站客户",
                "color": "warning",
                "tag_source": "system",
                "is_enabled": True,
            },
            {
                "code": "high_recharge",
                "name": "充值多",
                "color": "success",
                "tag_source": "system",
                "is_enabled": True,
            },
            {
                "code": "high_usage",
                "name": "消费多",
                "color": "primary",
                "tag_source": "system",
                "is_enabled": True,
            },
        ],
    )


def downgrade() -> None:
    op.drop_table("sync_logs")
    op.drop_table("group_rate_snapshots")
    op.drop_table("alert_events")
    op.drop_table("alert_rules")
    op.drop_table("customer_tag_assignments")
    op.drop_table("tag_rules")
    op.drop_table("tag_definitions")
    op.drop_table("customer_balance_history")
    op.drop_table("customer_usage_snapshots")
    op.drop_table("customer_balance_snapshots")
    op.drop_table("customers")
    op.drop_table("source_credentials")
    op.drop_table("data_sources")
