from datetime import datetime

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
