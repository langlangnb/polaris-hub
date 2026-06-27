from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class GroupRateSnapshotOut(ORMModel):
    id: int
    data_source_id: int
    data_source_name: str | None = None
    group_external_id: str | None
    group_name: str
    group_desc: str | None
    platform_name: str | None
    rate_multiplier: float
    status: str | None
    captured_at: datetime
    raw_payload_json: dict
    previous_rate_multiplier: float | None = None
    rate_change: float | None = None
    rate_change_percent: float | None = None
    rate_change_direction: str | None = None


class GroupRateSourceSyncOut(BaseModel):
    data_source_id: int
    data_source_name: str | None = None
    status: str = "idle"
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_message: str | None = None
    count: int | None = None
    changed: int | None = None
    removed: int | None = None


class GroupRateCurrentMetaOut(BaseModel):
    source_count: int = 0
    success_count: int = 0
    failed_count: int = 0
    running_count: int = 0
    latest_started_at: datetime | None = None
    latest_finished_at: datetime | None = None
    latest_error: str | None = None
    latest_error_source_name: str | None = None
    results: list[GroupRateSourceSyncOut] = Field(default_factory=list)


class GroupRateCurrentResponse(BaseModel):
    items: list[GroupRateSnapshotOut] = Field(default_factory=list)
    latest_sync: GroupRateCurrentMetaOut = Field(default_factory=GroupRateCurrentMetaOut)
