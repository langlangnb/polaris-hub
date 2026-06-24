from datetime import datetime

from app.schemas.common import ORMModel


class SyncLogOut(ORMModel):
    id: int
    data_source_id: int | None
    data_source_name: str | None = None
    sync_type: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    request_meta_json: dict | None
    response_meta_json: dict | None
    error_message: str | None
    duration_seconds: float | None = None
