from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import ORMModel


class CustomerOut(ORMModel):
    id: int
    data_source_id: int
    external_user_id: int
    email: str
    username: str | None
    role: str
    status: str
    balance: float
    total_recharged: float
    concurrency_limit: int
    current_concurrency: int
    allowed_groups_json: list | dict | None
    last_active_at: datetime | None
    last_used_at: datetime | None
    today_actual_cost: float | None = None
    total_actual_cost: float | None = None
    avg_daily_cost_3d: float | None = None
    predicted_remain_days: float | None = None
    balance_health: str | None = None
    created_at: datetime
    updated_at: datetime


class CustomerListSummary(BaseModel):
    healthy: int = 0
    low: int = 0
    warning: int = 0
    empty: int = 0
    active_today: int = 0


class CustomerListOut(BaseModel):
    items: list[CustomerOut]
    total: int
    page: int
    page_size: int
    total_pages: int
    summary: CustomerListSummary


class CustomerBalanceSnapshotOut(ORMModel):
    id: int
    balance: float
    total_recharged: float
    captured_at: datetime


class CustomerUsageSnapshotOut(ORMModel):
    id: int
    today_actual_cost: float
    total_actual_cost: float
    by_platform_json: list | dict | None
    captured_at: datetime


class CustomerBalanceHistoryOut(ORMModel):
    id: int
    external_record_id: int
    code: str | None
    type: str
    value: float
    status: str
    used_by: int | None
    used_at: datetime | None
    created_at_remote: datetime | None
    notes: str | None
    captured_at: datetime


class ManualTagRequest(BaseModel):
    tag_definition_id: int
