from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ORMModel, TimestampedModel


class PoolDispatchPolicyConfigBase(BaseModel):
    auto_circuit_enabled: bool = True
    recover_after_minutes: int = 10
    slow_alert_threshold_ms: int = 20000
    slow_alert_count_threshold: int = 4
    circuit_threshold_ms: int = 50000
    speed_weight: float = 30
    stability_weight: float = 25
    capacity_weight: float = 20
    cost_weight: float = 10
    priority_weight: float = 10
    maturity_weight: float = 5
    manual_weight_bias: float = 1
    is_weight_override_enabled: bool = False


class PoolDispatchPolicyConfigUpdate(BaseModel):
    auto_circuit_enabled: bool | None = None
    recover_after_minutes: int | None = None
    slow_alert_threshold_ms: int | None = None
    slow_alert_count_threshold: int | None = None
    circuit_threshold_ms: int | None = None
    speed_weight: float | None = None
    stability_weight: float | None = None
    capacity_weight: float | None = None
    cost_weight: float | None = None
    priority_weight: float | None = None
    maturity_weight: float | None = None
    manual_weight_bias: float | None = None
    is_weight_override_enabled: bool | None = None


class PoolDispatchPolicyConfigOut(ORMModel):
    id: int | None = None
    pool_db_source_id: int | None = None
    pool_account_snapshot_id: int | None = None
    auto_circuit_enabled: bool = True
    recover_after_minutes: int = 10
    slow_alert_threshold_ms: int = 20000
    slow_alert_count_threshold: int = 4
    circuit_threshold_ms: int = 50000
    speed_weight: float = 30
    stability_weight: float = 25
    capacity_weight: float = 20
    cost_weight: float = 10
    priority_weight: float = 10
    maturity_weight: float = 5
    manual_weight_bias: float = 1
    is_weight_override_enabled: bool = False


class PoolDbSourceBase(BaseModel):
    name: str
    platform: str = "sub2api_db"
    host: str
    port: int = 5432
    dbname: str
    username: str
    sslmode: str = "disable"
    connect_timeout_seconds: int = 8
    is_enabled: bool = True


class PoolDbSourceCreate(PoolDbSourceBase):
    password: str
    default_policy: PoolDispatchPolicyConfigBase | None = None


class PoolDbSourceUpdate(BaseModel):
    name: str | None = None
    host: str | None = None
    port: int | None = None
    dbname: str | None = None
    username: str | None = None
    password: str | None = None
    sslmode: str | None = None
    connect_timeout_seconds: int | None = None
    is_enabled: bool | None = None
    default_policy: PoolDispatchPolicyConfigUpdate | None = None


class PoolDbSourceOut(TimestampedModel):
    id: int
    name: str
    platform: str
    host: str
    port: int
    dbname: str
    username: str
    sslmode: str
    connect_timeout_seconds: int
    is_enabled: bool
    health_status: str
    last_connected_at: datetime | None
    last_sync_at: datetime | None
    last_error: str | None
    default_policy: PoolDispatchPolicyConfigOut | None = None


class PoolSourceTestResult(BaseModel):
    success: bool
    message: str
    checked_tables: list[str] = Field(default_factory=list)
    checked_columns: dict[str, list[str]] = Field(default_factory=dict)


class PoolDashboardSummary(BaseModel):
    total_sources: int
    healthy_sources: int
    total_accounts: int
    schedulable_accounts: int
    warning_accounts: int
    circuit_open_accounts: int
    manual_disabled_accounts: int


class PoolAccountListItem(ORMModel):
    id: int
    pool_db_source_id: int
    remote_account_id: int
    name: str
    platform: str
    type: str
    status: str
    schedulable: bool
    rate_multiplier: float
    priority: int
    base_priority: int | None = None
    priority_penalty_level: int = 0
    priority_penalty_value: int = 0
    priority_recover_at: datetime | None = None
    is_priority_degraded: bool = False
    concurrency: int
    load_factor: int | None
    group_names_json: list[str] | None
    last_used_at: datetime | None
    expires_at: datetime | None
    rate_limited_at: datetime | None
    rate_limit_reset_at: datetime | None
    overload_until: datetime | None
    temp_unschedulable_until: datetime | None
    temp_unschedulable_reason: str | None
    error_message: str | None
    synced_at: datetime
    source_name: str | None = None
    avg_first_token_ms_10: float | None = None
    max_first_token_ms_10: int | None = None
    slow_over_20s_count_10: int = 0
    latest_first_token_ms: int | None = None
    usage_count_1d: int = 0
    actual_cost_1d: float = 0
    actual_cost_7d: float = 0
    speed_score: float | None = None
    stability_score: float | None = None
    capacity_score: float | None = None
    cost_score: float | None = None
    priority_score: float | None = None
    maturity_score: float | None = None
    dispatch_score: float | None = None
    dispatch_weight: float | None = None
    is_dispatch_eligible: bool | None = None
    dispatch_block_reason: str | None = None
    capacity_status: str = "healthy"
    circuit_status: str = "open"


class PoolAccountListSummary(BaseModel):
    total: int = 0
    schedulable: int = 0
    warning: int = 0
    circuit_open: int = 0
    manual_disabled: int = 0
    avg_first_token_ms: float | None = None
    slow_accounts: int = 0


class PoolAccountListResponse(BaseModel):
    items: list[PoolAccountListItem]
    total: int
    page: int
    page_size: int
    total_pages: int
    summary: PoolAccountListSummary = Field(default_factory=PoolAccountListSummary)


class PoolAccountRecentUsage(BaseModel):
    created_at: datetime
    first_token_ms: int
    duration_ms: int | None = None
    actual_cost: float = 0
    model: str | None = None
    request_id: str | None = None


class PoolAccountDetail(PoolAccountListItem):
    recent_usage: list[PoolAccountRecentUsage] = Field(default_factory=list)


class PoolDispatchToggleRequest(BaseModel):
    schedulable: bool
    reason: str | None = None


class PoolRateMultiplierUpdateRequest(BaseModel):
    rate_multiplier: float
    reason: str | None = None


class PoolManualRecoverRequest(BaseModel):
    reason: str | None = None


class PoolRateBindingBase(BaseModel):
    upstream_data_source_id: int
    upstream_group_key: str
    upstream_group_external_id: str | None = None
    upstream_group_name: str
    upstream_group_desc: str | None = None
    upstream_platform_name: str | None = None
    pool_db_source_id: int
    pool_account_snapshot_id: int
    multiplier_factor: float = 1
    is_enabled: bool = True


class PoolRateBindingCreate(PoolRateBindingBase):
    pass


class PoolRateBindingUpdate(BaseModel):
    upstream_data_source_id: int | None = None
    upstream_group_key: str | None = None
    upstream_group_external_id: str | None = None
    upstream_group_name: str | None = None
    upstream_group_desc: str | None = None
    upstream_platform_name: str | None = None
    pool_db_source_id: int | None = None
    pool_account_snapshot_id: int | None = None
    multiplier_factor: float | None = None
    is_enabled: bool | None = None


class PoolRateBindingOut(TimestampedModel):
    id: int
    upstream_data_source_id: int
    upstream_source_name: str | None = None
    upstream_group_key: str
    upstream_group_external_id: str | None = None
    upstream_group_name: str
    upstream_group_desc: str | None = None
    upstream_platform_name: str | None = None
    pool_db_source_id: int
    pool_source_name: str | None = None
    pool_account_snapshot_id: int
    pool_account_name: str | None = None
    multiplier_factor: float
    is_enabled: bool
    current_group_rate: float | None = None
    target_rate: float | None = None
    last_applied_rate: float | None = None
    last_applied_at: datetime | None = None
    last_error: str | None = None


class PoolDispatchEventOut(ORMModel):
    id: int
    pool_db_source_id: int
    pool_account_snapshot_id: int | None
    event_type: str
    status: str
    actor: str | None
    reason: str | None
    before_value_json: dict | None
    after_value_json: dict | None
    payload_json: dict | None
    happened_at: datetime
    source_name: str | None = None
    account_name: str | None = None


class PoolRankingItem(BaseModel):
    account_id: int
    snapshot_id: int | None = None
    source_name: str | None = None
    account_name: str
    platform: str
    priority: int | None = None
    base_priority: int | None = None
    priority_penalty_level: int = 0
    priority_penalty_value: int = 0
    priority_recover_at: datetime | None = None
    is_priority_degraded: bool = False
    groups: list[str] = Field(default_factory=list)
    avg_first_token_ms_10: float | None = None
    max_first_token_ms_10: int | None = None
    slow_over_20s_count_10: int = 0
    latest_first_token_ms: int | None = None
    latest_used_at: datetime | None = None
    actual_cost_1d: float = 0
    actual_cost_7d: float = 0
    recent_first_token_values: list[int] = Field(default_factory=list)
    speed_score: float | None = None
    stability_score: float | None = None
    capacity_score: float | None = None
    cost_score: float | None = None
    priority_score: float | None = None
    maturity_score: float | None = None
    dispatch_score: float | None = None
    dispatch_weight: float | None = None
    is_dispatch_eligible: bool | None = None
    dispatch_block_reason: str | None = None


class PoolRankingListResponse(BaseModel):
    items: list[PoolRankingItem] = Field(default_factory=list)
    window_hours: int
    snapshot_at: datetime | None = None
    updated_at: datetime | None = None
