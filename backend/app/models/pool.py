from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class PoolDbSource(Base, TimestampMixin):
    __tablename__ = "pool_db_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    platform: Mapped[str] = mapped_column(String(30), nullable=False, default="sub2api_db")
    host: Mapped[str] = mapped_column(String(255), nullable=False)
    port: Mapped[int] = mapped_column(nullable=False, default=5432)
    dbname: Mapped[str] = mapped_column(String(120), nullable=False)
    username: Mapped[str] = mapped_column(String(120), nullable=False)
    password_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    sslmode: Mapped[str] = mapped_column(String(20), nullable=False, default="disable")
    connect_timeout_seconds: Mapped[int] = mapped_column(nullable=False, default=8)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    health_status: Mapped[str] = mapped_column(String(20), nullable=False, default="healthy")
    last_connected_at: Mapped[datetime | None]
    last_sync_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)


class PoolAccountSnapshot(Base):
    __tablename__ = "pool_account_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "pool_db_source_id",
            "remote_account_id",
            name="uq_pool_account_snapshots_source_remote_account_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pool_db_source_id: Mapped[int] = mapped_column(ForeignKey("pool_db_sources.id"), nullable=False)
    remote_account_id: Mapped[int] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    platform: Mapped[str] = mapped_column(String(50), nullable=False)
    type: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    schedulable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rate_multiplier: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=1)
    priority: Mapped[int] = mapped_column(nullable=False, default=50)
    concurrency: Mapped[int] = mapped_column(nullable=False, default=0)
    load_factor: Mapped[int | None]
    group_names_json: Mapped[list[str] | None] = mapped_column(JSON)
    last_used_at: Mapped[datetime | None]
    expires_at: Mapped[datetime | None]
    rate_limited_at: Mapped[datetime | None]
    rate_limit_reset_at: Mapped[datetime | None]
    overload_until: Mapped[datetime | None]
    temp_unschedulable_until: Mapped[datetime | None]
    temp_unschedulable_reason: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    raw_payload_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PoolAccountMetricSnapshot(Base):
    __tablename__ = "pool_account_metric_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "pool_account_snapshot_id",
            name="uq_pool_account_metric_snapshots_account_id",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pool_account_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("pool_account_snapshots.id"),
        nullable=False,
    )
    avg_first_token_ms_10: Mapped[float | None] = mapped_column(Numeric(18, 6))
    max_first_token_ms_10: Mapped[int | None]
    slow_over_20s_count_10: Mapped[int] = mapped_column(nullable=False, default=0)
    latest_first_token_ms: Mapped[int | None]
    latest_used_at: Mapped[datetime | None]
    recent_first_token_values_json: Mapped[list[int] | None] = mapped_column(JSON)
    recent_usage_json: Mapped[list[dict] | None] = mapped_column(JSON)
    usage_count_1d: Mapped[int] = mapped_column(nullable=False, default=0)
    actual_cost_1d: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    actual_cost_7d: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    speed_score: Mapped[float | None] = mapped_column(Numeric(18, 6))
    stability_score: Mapped[float | None] = mapped_column(Numeric(18, 6))
    capacity_score: Mapped[float | None] = mapped_column(Numeric(18, 6))
    cost_score: Mapped[float | None] = mapped_column(Numeric(18, 6))
    priority_score: Mapped[float | None] = mapped_column(Numeric(18, 6))
    maturity_score: Mapped[float | None] = mapped_column(Numeric(18, 6))
    dispatch_score: Mapped[float | None] = mapped_column(Numeric(18, 6))
    dispatch_weight: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=0)
    is_dispatch_eligible: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    dispatch_block_reason: Mapped[str | None] = mapped_column(String(60))
    capacity_status: Mapped[str] = mapped_column(String(30), nullable=False, default="healthy")
    circuit_status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PoolRankingSnapshot(Base):
    __tablename__ = "pool_ranking_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "pool_account_snapshot_id",
            "window_hours",
            name="uq_pool_ranking_snapshots_account_window",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pool_db_source_id: Mapped[int] = mapped_column(ForeignKey("pool_db_sources.id"), nullable=False)
    pool_account_snapshot_id: Mapped[int] = mapped_column(
        ForeignKey("pool_account_snapshots.id"),
        nullable=False,
    )
    window_hours: Mapped[int] = mapped_column(nullable=False)
    avg_first_token_ms_10: Mapped[float | None] = mapped_column(Numeric(18, 6))
    max_first_token_ms_10: Mapped[int | None]
    slow_over_20s_count_10: Mapped[int] = mapped_column(nullable=False, default=0)
    latest_first_token_ms: Mapped[int | None]
    latest_used_at: Mapped[datetime | None]
    recent_first_token_values_json: Mapped[list[int] | None] = mapped_column(JSON)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PoolDispatchPolicy(Base, TimestampMixin):
    __tablename__ = "pool_dispatch_policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    pool_db_source_id: Mapped[int | None] = mapped_column(ForeignKey("pool_db_sources.id"))
    pool_account_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("pool_account_snapshots.id"))
    auto_circuit_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    recover_after_minutes: Mapped[int] = mapped_column(nullable=False, default=10)
    slow_alert_threshold_ms: Mapped[int] = mapped_column(nullable=False, default=20000)
    slow_alert_count_threshold: Mapped[int] = mapped_column(nullable=False, default=4)
    circuit_threshold_ms: Mapped[int] = mapped_column(nullable=False, default=50000)
    speed_weight: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=30)
    stability_weight: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=25)
    capacity_weight: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=20)
    cost_weight: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=10)
    priority_weight: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=10)
    maturity_weight: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=5)
    manual_weight_bias: Mapped[float] = mapped_column(Numeric(18, 6), nullable=False, default=1)
    is_weight_override_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class PoolDispatchEvent(Base):
    __tablename__ = "pool_dispatch_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    pool_db_source_id: Mapped[int] = mapped_column(ForeignKey("pool_db_sources.id"), nullable=False)
    pool_account_snapshot_id: Mapped[int | None] = mapped_column(ForeignKey("pool_account_snapshots.id"))
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="success")
    actor: Mapped[str | None] = mapped_column(String(120))
    reason: Mapped[str | None] = mapped_column(Text)
    before_value_json: Mapped[dict | None] = mapped_column(JSON)
    after_value_json: Mapped[dict | None] = mapped_column(JSON)
    payload_json: Mapped[dict | None] = mapped_column(JSON)
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PoolRateBinding(Base, TimestampMixin):
    __tablename__ = "pool_rate_bindings"
    __table_args__ = (
        Index(
            "ix_pool_rate_bindings_upstream_source_group_key",
            "upstream_data_source_id",
            "upstream_group_key",
        ),
        UniqueConstraint(
            "pool_account_snapshot_id",
            name="uq_pool_rate_bindings_account_snapshot",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    upstream_data_source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), nullable=False)
    upstream_group_key: Mapped[str] = mapped_column(String(220), nullable=False)
    upstream_group_external_id: Mapped[str | None] = mapped_column(String(120))
    upstream_group_name: Mapped[str] = mapped_column(String(150), nullable=False)
    upstream_group_desc: Mapped[str | None] = mapped_column(Text)
    upstream_platform_name: Mapped[str | None] = mapped_column(String(50))
    pool_db_source_id: Mapped[int] = mapped_column(ForeignKey("pool_db_sources.id"), nullable=False)
    pool_account_snapshot_id: Mapped[int] = mapped_column(ForeignKey("pool_account_snapshots.id"), nullable=False)
    multiplier_factor: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False, default=1)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_applied_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 6))
    last_applied_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(Text)

    upstream_source = relationship("DataSource")
    pool_source = relationship("PoolDbSource")
    pool_account = relationship("PoolAccountSnapshot")
