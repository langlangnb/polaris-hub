import asyncio
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.models.sync_log import SyncLog
from app.services.source_balance import source_balance_service


async def sync_source_balance_once(db: Session, source: DataSource) -> dict:
    log = SyncLog(
        data_source_id=source.id,
        sync_type="source_balance",
        status="running",
        started_at=datetime.now(timezone.utc),
        request_meta_json={"data_source_id": source.id, "data_source_name": source.name},
    )
    db.add(log)
    db.commit()
    db.refresh(log)

    try:
        balance = await source_balance_service.sync_balance_snapshot(db, source)
        log.status = "success"
        log.finished_at = datetime.now(timezone.utc)
        log.response_meta_json = {
            "data_source_id": source.id,
            "amount": balance.amount,
            "unit": balance.unit,
            "raw_value": balance.raw_value,
        }
        db.add(log)
        db.commit()
        return {
            "amount": balance.amount,
            "unit": balance.unit,
            "raw_value": balance.raw_value,
        }
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        tracked_source = db.get(DataSource, source.id)
        tracked_log = db.get(SyncLog, log.id)
        if tracked_source is not None:
            error_message = source_balance_service.persist_error_state(db, tracked_source, exc)
        else:
            error_message = source_balance_service.format_error(exc)
        if tracked_log is not None:
            tracked_log.status = "failed"
            tracked_log.finished_at = datetime.now(timezone.utc)
            tracked_log.error_message = error_message
            db.add(tracked_log)
            db.commit()
        raise


def run_source_balance_sync(db: Session, source: DataSource) -> dict:
    return asyncio.run(sync_source_balance_once(db, source))
