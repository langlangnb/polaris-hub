from datetime import datetime, timedelta, timezone
from threading import Lock

from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.models.sync_log import SyncLog
from app.services.collectors.upstream_newapi import upstream_newapi_collector
from app.services.collectors.upstream_sub2api import upstream_sub2api_collector
from app.services.rate_bindings import rate_binding_service


SOURCE_SYNC_COOLDOWN_SECONDS = 15

_source_locks_guard = Lock()
_source_locks: dict[int, Lock] = {}
_source_last_started_at: dict[int, datetime] = {}


def _get_source_lock(source_id: int) -> Lock:
    with _source_locks_guard:
        lock = _source_locks.get(source_id)
        if lock is None:
            lock = Lock()
            _source_locks[source_id] = lock
        return lock


def _normalize_sync_result(result: object) -> dict:
    if isinstance(result, dict):
        normalized = dict(result)
    else:
        normalized = {"count": int(result or 0)}
    normalized["count"] = int(normalized.get("count") or normalized.get("total") or 0)
    return normalized


async def sync_group_rates(db: Session, data_source: DataSource, *, force: bool = False) -> dict:
    source_id = data_source.id
    now = datetime.now(timezone.utc)
    source_lock = _get_source_lock(source_id)

    if not source_lock.acquire(blocking=False):
        return {
            "skipped": True,
            "reason": "already_running",
            "count": 0,
            "cooldown_seconds": SOURCE_SYNC_COOLDOWN_SECONDS,
        }

    try:
        last_started_at = _source_last_started_at.get(source_id)
        if (
            not force
            and last_started_at is not None
            and now - last_started_at < timedelta(seconds=SOURCE_SYNC_COOLDOWN_SECONDS)
        ):
            remain_seconds = SOURCE_SYNC_COOLDOWN_SECONDS - int((now - last_started_at).total_seconds())
            return {
                "skipped": True,
                "reason": "source_cooldown",
                "count": 0,
                "cooldown_seconds": max(remain_seconds, 1),
            }
        _source_last_started_at[source_id] = now
        return await _sync_group_rates_locked(db, data_source)
    finally:
        source_lock.release()


async def _sync_group_rates_locked(db: Session, data_source: DataSource) -> dict:
    source_id = data_source.id
    log = SyncLog(
        data_source_id=data_source.id,
        sync_type="group_rates",
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(log)
    db.commit()
    log_id = log.id
    try:
        result = (
            await upstream_sub2api_collector.sync_rates(db, data_source)
            if data_source.platform == "sub2api"
            else await upstream_newapi_collector.sync_rates(db, data_source)
        )
        meta = _normalize_sync_result(result)
        binding_meta = rate_binding_service.apply_bindings_for_source(db, data_source.id, actor="system")
        data_source.last_sync_at = datetime.now(timezone.utc)
        data_source.health_status = "healthy"
        data_source.last_error = None
        log.status = "success"
        log.finished_at = datetime.now(timezone.utc)
        meta["binding_meta"] = binding_meta
        log.response_meta_json = meta
        db.add(data_source)
        db.add(log)
        db.commit()
        return meta
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        tracked_source = db.get(DataSource, source_id)
        tracked_log = db.get(SyncLog, log_id) if log_id is not None else None

        if tracked_source is not None:
            tracked_source.health_status = "error"
            tracked_source.last_error = str(exc)
            db.add(tracked_source)

        if tracked_log is not None:
            tracked_log.status = "failed"
            tracked_log.finished_at = datetime.now(timezone.utc)
            tracked_log.error_message = str(exc)
            db.add(tracked_log)

        try:
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
        raise
