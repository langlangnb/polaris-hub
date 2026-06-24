from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.models.sync_log import SyncLog
from app.services.collectors.own_sub2api_admin import own_sub2api_admin_collector


async def sync_own_customers(db: Session, data_source: DataSource) -> dict:
    log = SyncLog(
        data_source_id=data_source.id,
        sync_type="customers",
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(log)
    db.commit()
    try:
        result = await own_sub2api_admin_collector.sync_all(db, data_source)
        data_source.last_sync_at = datetime.now(timezone.utc)
        data_source.health_status = "healthy"
        data_source.last_error = None
        log.status = "success"
        log.finished_at = datetime.now(timezone.utc)
        log.response_meta_json = result
        db.add(data_source)
        db.add(log)
        db.commit()
        return result
    except Exception as exc:  # noqa: BLE001
        data_source.health_status = "error"
        data_source.last_error = str(exc)
        log.status = "failed"
        log.finished_at = datetime.now(timezone.utc)
        log.error_message = str(exc)
        db.add(data_source)
        db.add(log)
        db.commit()
        raise
