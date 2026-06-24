from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.pool import PoolDbSource
from app.models.sync_log import SyncLog
from app.services.pool_dispatch import pool_dispatch_service


def run_pool_source_sync(
    db: Session,
    source: PoolDbSource,
    *,
    refresh_metrics: bool = True,
) -> dict:
    result = pool_dispatch_service.sync_source(db, source, refresh_metrics=refresh_metrics)
    return {
        "accounts_count": result.accounts_count,
        "refreshed_metric_account_ids": result.refreshed_metric_account_ids,
    }


def run_pool_metrics_refresh(db: Session, source: PoolDbSource) -> dict:
    log = SyncLog(
        data_source_id=None,
        sync_type="pool_db_metrics",
        status="running",
        started_at=datetime.now(timezone.utc),
        request_meta_json={"pool_db_source_id": source.id, "source_name": source.name},
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    try:
        refreshed_ids = pool_dispatch_service.refresh_metrics_only(db, source)
        log.status = "success"
        log.finished_at = datetime.now(timezone.utc)
        log.response_meta_json = {
            "pool_db_source_id": source.id,
            "refreshed_metric_account_ids": refreshed_ids,
        }
        db.add(log)
        db.commit()
        return {"refreshed_metric_account_ids": refreshed_ids}
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        tracked_source = db.get(PoolDbSource, source.id)
        tracked_log = db.get(SyncLog, log.id)
        if tracked_source is not None:
            tracked_source.health_status = "error"
            tracked_source.last_error = str(exc)
            db.add(tracked_source)
        if tracked_log is not None:
            tracked_log.status = "failed"
            tracked_log.finished_at = datetime.now(timezone.utc)
            tracked_log.error_message = str(exc)
            db.add(tracked_log)
        db.commit()
        raise


def run_pool_auto_recover(db: Session, source: PoolDbSource) -> dict:
    log = SyncLog(
        data_source_id=None,
        sync_type="pool_db_recover",
        status="running",
        started_at=datetime.now(timezone.utc),
        request_meta_json={"pool_db_source_id": source.id, "source_name": source.name},
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    try:
        recovered = pool_dispatch_service.run_auto_recover(db, source)
        log.status = "success"
        log.finished_at = datetime.now(timezone.utc)
        log.response_meta_json = {"pool_db_source_id": source.id, "recovered": recovered}
        db.add(log)
        db.commit()
        return {"recovered": recovered}
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        tracked_source = db.get(PoolDbSource, source.id)
        tracked_log = db.get(SyncLog, log.id)
        if tracked_source is not None:
            tracked_source.health_status = "error"
            tracked_source.last_error = str(exc)
            db.add(tracked_source)
        if tracked_log is not None:
            tracked_log.status = "failed"
            tracked_log.finished_at = datetime.now(timezone.utc)
            tracked_log.error_message = str(exc)
            db.add(tracked_log)
        db.commit()
        raise
