from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AdminUser
from app.core.database import get_db
from app.models.data_source import DataSource
from app.models.pool import PoolDbSource
from app.models.sync_log import SyncLog
from app.schemas.sync_log import SyncLogOut


router = APIRouter(dependencies=[AdminUser])


@router.get("", response_model=list[SyncLogOut])
def list_sync_logs(
    db: Session = Depends(get_db),
    status_value: str | None = Query(default=None, alias="status"),
    sync_type: str | None = None,
    data_source_id: int | None = None,
    keyword: str | None = None,
) -> list[SyncLogOut]:
    stmt = (
        select(
            SyncLog,
            DataSource.name.label("data_source_name"),
            PoolDbSource.name.label("pool_source_name"),
        )
        .outerjoin(
            DataSource,
            DataSource.id == SyncLog.data_source_id,
        )
        .outerjoin(
            PoolDbSource,
            SyncLog.request_meta_json["pool_db_source_id"].as_integer() == PoolDbSource.id,
        )
    )
    if status_value:
        stmt = stmt.where(SyncLog.status == status_value)
    if sync_type:
        stmt = stmt.where(SyncLog.sync_type == sync_type)
    if data_source_id is not None:
        stmt = stmt.where(SyncLog.data_source_id == data_source_id)
    if keyword:
        stmt = stmt.where(
            or_(
                SyncLog.error_message.ilike(f"%{keyword}%"),
                SyncLog.sync_type.ilike(f"%{keyword}%"),
                DataSource.name.ilike(f"%{keyword}%"),
                PoolDbSource.name.ilike(f"%{keyword}%"),
            )
        )
    rows = db.execute(stmt.order_by(desc(SyncLog.started_at)).limit(500)).all()
    return [
        SyncLogOut.model_validate(
            {
                **log.__dict__,
                "data_source_name": data_source_name or pool_source_name,
                "duration_seconds": (
                    (log.finished_at - log.started_at).total_seconds()
                    if log.finished_at and log.started_at
                    else None
                ),
            }
        )
        for log, data_source_name, pool_source_name in rows
    ]
