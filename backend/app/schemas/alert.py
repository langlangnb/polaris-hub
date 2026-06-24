from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import ORMModel


class AlertRuleCreate(BaseModel):
    name: str
    target_scope_json: dict
    trigger_type: str
    severity: str
    config_json: dict
    cooldown_minutes: int = 30
    channel_json: dict
    is_enabled: bool = True


class AlertRuleUpdate(BaseModel):
    name: str | None = None
    target_scope_json: dict | None = None
    trigger_type: str | None = None
    severity: str | None = None
    config_json: dict | None = None
    cooldown_minutes: int | None = None
    channel_json: dict | None = None
    is_enabled: bool | None = None


class AlertRuleOut(ORMModel):
    id: int
    name: str
    target_scope_json: dict
    trigger_type: str
    severity: str
    config_json: dict
    cooldown_minutes: int
    channel_json: dict
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class AlertEventOut(ORMModel):
    id: int
    alert_rule_id: int
    rule_name: str | None = None
    trigger_type: str | None = None
    entity_type: str
    entity_key: str
    dedupe_key: str
    severity: str
    title: str
    message: str
    payload_json: dict
    status: str
    triggered_at: datetime
    sent_at: datetime | None
    resolved_at: datetime | None


class AlertSummaryOut(BaseModel):
    total: int
    unresolved: int
    critical: int
    unresolved_critical: int
    data_source: int
    upstream_low_balance: int
    sync_failure: int
    rate_change: int
    customer_balance: int
    pool_account: int
    new_today: int
