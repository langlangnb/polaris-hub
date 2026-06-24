from datetime import datetime, timedelta, timezone

from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import AdminUser
from app.core.database import SessionLocal, get_db
from app.jobs.group_rate_sync import sync_group_rates
from app.models.data_source import DataSource
from app.models.group_rate import GroupRateSnapshot
from app.models.sync_log import SyncLog
from app.schemas.group_rate import GroupRateSnapshotOut


router = APIRouter(dependencies=[AdminUser])

GROUP_RATE_SYNC_COOLDOWN_SECONDS = 15
_last_sync_started_at: datetime | None = None
_sync_all_lock = Lock()


def _group_identity(snapshot: GroupRateSnapshot) -> tuple[int, str, str]:
    group_key = snapshot.group_external_id or snapshot.group_name
    return (snapshot.data_source_id, str(group_key), snapshot.group_name)


def _ranked_group_rate_snapshot_rows(
    db: Session,
    *,
    include_disabled: bool,
) -> list[tuple[GroupRateSnapshot, int]]:
    row_number = func.row_number().over(
        partition_by=(
            GroupRateSnapshot.data_source_id,
            func.coalesce(GroupRateSnapshot.group_external_id, GroupRateSnapshot.group_name),
        ),
        order_by=(desc(GroupRateSnapshot.captured_at), desc(GroupRateSnapshot.id)),
    )
    ranked = (
        select(GroupRateSnapshot.id.label("id"), row_number.label("rn"))
        .join(DataSource, GroupRateSnapshot.data_source_id == DataSource.id)
        .where(
            or_(GroupRateSnapshot.status.is_(None), GroupRateSnapshot.status != "removed"),
            DataSource.source_kind == "upstream_rate",
        )
    )
    if not include_disabled:
        ranked = ranked.where(DataSource.is_enabled.is_(True))
    ranked = ranked.subquery()
    stmt = (
        select(GroupRateSnapshot, ranked.c.rn)
        .join(ranked, GroupRateSnapshot.id == ranked.c.id)
        .options(selectinload(GroupRateSnapshot.data_source))
        .where(ranked.c.rn <= 2)
        .order_by(GroupRateSnapshot.data_source_id, GroupRateSnapshot.group_name, ranked.c.rn)
    )
    return [(snapshot, int(rn)) for snapshot, rn in db.execute(stmt).all()]


def _latest_success_sync_count_map(
    db: Session,
    *,
    include_disabled: bool,
) -> dict[int, int | None]:
    row_number = func.row_number().over(
        partition_by=SyncLog.data_source_id,
        order_by=(desc(SyncLog.finished_at), desc(SyncLog.started_at), desc(SyncLog.id)),
    )
    ranked = (
        select(
            SyncLog.data_source_id.label("data_source_id"),
            SyncLog.response_meta_json.label("response_meta_json"),
            row_number.label("rn"),
        )
        .join(DataSource, SyncLog.data_source_id == DataSource.id)
        .where(
            SyncLog.sync_type == "group_rates",
            SyncLog.status == "success",
            DataSource.source_kind == "upstream_rate",
        )
    )
    if not include_disabled:
        ranked = ranked.where(DataSource.is_enabled.is_(True))
    ranked = ranked.subquery()

    counts: dict[int, int | None] = {}
    for source_id, response_meta_json in db.execute(
        select(ranked.c.data_source_id, ranked.c.response_meta_json).where(ranked.c.rn == 1)
    ).all():
        raw_count = (
            response_meta_json.get("count")
            if isinstance(response_meta_json, dict)
            else None
        )
        try:
            counts[int(source_id)] = int(raw_count) if raw_count is not None else None
        except (TypeError, ValueError):
            counts[int(source_id)] = None
    return counts


def _latest_group_rate_snapshot_pairs(
    db: Session,
) -> list[tuple[GroupRateSnapshot, GroupRateSnapshot | None]]:
    include_disabled = False
    ranked_rows = _ranked_group_rate_snapshot_rows(db, include_disabled=include_disabled)
    if not ranked_rows:
        include_disabled = True
        ranked_rows = _ranked_group_rate_snapshot_rows(db, include_disabled=include_disabled)
    latest_success_counts = _latest_success_sync_count_map(db, include_disabled=include_disabled)

    grouped: dict[tuple[int, str, str], dict[int, GroupRateSnapshot]] = {}
    latest_captured_at_by_source: dict[int, datetime] = {}
    for snapshot, rn in ranked_rows:
        grouped.setdefault(_group_identity(snapshot), {})[rn] = snapshot
        if rn != 1:
            continue
        current_latest = latest_captured_at_by_source.get(snapshot.data_source_id)
        if current_latest is None or snapshot.captured_at > current_latest:
            latest_captured_at_by_source[snapshot.data_source_id] = snapshot.captured_at

    pairs: list[tuple[GroupRateSnapshot, GroupRateSnapshot | None]] = []
    for snapshot_map in grouped.values():
        current = snapshot_map.get(1)
        if current is None:
            continue
        latest_success_count = latest_success_counts.get(current.data_source_id)
        if latest_success_count == 0:
            continue
        latest_captured_at = latest_captured_at_by_source.get(current.data_source_id)
        if latest_captured_at is not None and current.captured_at != latest_captured_at:
            continue
        pairs.append((current, snapshot_map.get(2)))

    pairs.sort(key=lambda item: (item[0].data_source_id, item[0].group_name))
    return pairs


def _serialize_snapshot(
    snapshot: GroupRateSnapshot,
    previous: GroupRateSnapshot | None = None,
) -> GroupRateSnapshotOut:
    sync_meta = (snapshot.raw_payload_json or {}).get("_sync", {})
    current_rate = float(snapshot.rate_multiplier)
    previous_rate = sync_meta.get("previous_rate_multiplier")
    if previous_rate is None and previous is not None:
        previous_rate = float(previous.rate_multiplier)
    previous_rate = float(previous_rate) if previous_rate is not None else None

    rate_change = sync_meta.get("rate_change")
    if rate_change is None and previous_rate is not None:
        rate_change = current_rate - previous_rate
    rate_change = float(rate_change) if rate_change is not None else None

    rate_change_percent = sync_meta.get("rate_change_percent")
    if rate_change_percent is None and previous_rate not in (None, 0) and rate_change is not None:
        rate_change_percent = (rate_change / previous_rate) * 100
    rate_change_percent = float(rate_change_percent) if rate_change_percent is not None else None

    direction = sync_meta.get("rate_change_direction")
    if not direction:
        if rate_change is None:
            direction = "first"
        elif rate_change > 0:
            direction = "up"
        elif rate_change < 0:
            direction = "down"
        else:
            direction = "same"

    return GroupRateSnapshotOut(
        id=snapshot.id,
        data_source_id=snapshot.data_source_id,
        data_source_name=snapshot.data_source_name,
        group_external_id=snapshot.group_external_id,
        group_name=snapshot.group_name,
        group_desc=snapshot.group_desc,
        platform_name=snapshot.platform_name,
        rate_multiplier=current_rate,
        status=snapshot.status,
        captured_at=snapshot.captured_at,
        raw_payload_json=snapshot.raw_payload_json or {},
        previous_rate_multiplier=previous_rate,
        rate_change=rate_change,
        rate_change_percent=rate_change_percent,
        rate_change_direction=direction,
    )


def _latest_group_rate_snapshots(db: Session) -> list[GroupRateSnapshot]:
    return [snapshot for snapshot, _ in _latest_group_rate_snapshot_pairs(db)]


def _latest_non_removed_group_rate_snapshots(db: Session) -> list[GroupRateSnapshot]:
    row_number = func.row_number().over(
        partition_by=(
            GroupRateSnapshot.data_source_id,
            func.coalesce(GroupRateSnapshot.group_external_id, GroupRateSnapshot.group_name),
        ),
        order_by=(desc(GroupRateSnapshot.captured_at), desc(GroupRateSnapshot.id)),
    )
    latest_ids = (
        select(GroupRateSnapshot.id.label("id"), row_number.label("rn"))
        .join(DataSource, GroupRateSnapshot.data_source_id == DataSource.id)
        .where(
            or_(GroupRateSnapshot.status.is_(None), GroupRateSnapshot.status != "removed"),
            DataSource.is_enabled.is_(True),
            DataSource.source_kind == "upstream_rate",
        )
        .subquery()
    )
    stmt = (
        select(GroupRateSnapshot)
        .join(latest_ids, GroupRateSnapshot.id == latest_ids.c.id)
        .options(selectinload(GroupRateSnapshot.data_source))
        .where(latest_ids.c.rn == 1)
        .order_by(GroupRateSnapshot.data_source_id, GroupRateSnapshot.group_name)
    )
    return list(db.scalars(stmt))


@router.get("/current", response_model=list[GroupRateSnapshotOut])
def get_current_group_rates(db: Session = Depends(get_db)) -> list[GroupRateSnapshotOut]:
    latest_pairs = _latest_group_rate_snapshot_pairs(db)
    return [_serialize_snapshot(snapshot, previous) for snapshot, previous in latest_pairs]


@router.get("/history", response_model=list[GroupRateSnapshotOut])
def get_group_rate_history(db: Session = Depends(get_db)) -> list[GroupRateSnapshotOut]:
    stmt = (
        select(GroupRateSnapshot)
        .options(selectinload(GroupRateSnapshot.data_source))
        .order_by(desc(GroupRateSnapshot.captured_at), desc(GroupRateSnapshot.id))
        .limit(500)
    )
    return [_serialize_snapshot(snapshot) for snapshot in db.scalars(stmt)]


@router.get("/sources/{source_id}/diff", response_model=list[GroupRateSnapshotOut])
def get_group_rate_diff(source_id: int, db: Session = Depends(get_db)) -> list[GroupRateSnapshotOut]:
    source = db.get(DataSource, source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="数据源不存在")

    row_number = func.row_number().over(
        partition_by=func.coalesce(GroupRateSnapshot.group_external_id, GroupRateSnapshot.group_name),
        order_by=(desc(GroupRateSnapshot.captured_at), desc(GroupRateSnapshot.id)),
    )
    ranked = (
        select(GroupRateSnapshot.id.label("id"), row_number.label("rn"))
        .where(GroupRateSnapshot.data_source_id == source_id)
        .subquery()
    )
    stmt = (
        select(GroupRateSnapshot)
        .join(ranked, GroupRateSnapshot.id == ranked.c.id)
        .options(selectinload(GroupRateSnapshot.data_source))
        .where(ranked.c.rn <= 2)
        .order_by(GroupRateSnapshot.group_name, desc(GroupRateSnapshot.captured_at), desc(GroupRateSnapshot.id))
    )
    snapshots = list(db.scalars(stmt))

    grouped: dict[str, list[GroupRateSnapshot]] = {}
    for snapshot in snapshots:
        key = snapshot.group_external_id or snapshot.group_name
        grouped.setdefault(str(key), []).append(snapshot)

    rows: list[GroupRateSnapshotOut] = []
    for group_snapshots in grouped.values():
        current = group_snapshots[0]
        previous = group_snapshots[1] if len(group_snapshots) > 1 else None
        rows.append(_serialize_snapshot(current, previous))
    rows.sort(key=lambda item: item.group_name)
    return rows


@router.post("/sync-now", response_model=dict)
async def sync_all_group_rates(
    force: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict:
    global _last_sync_started_at

    now = datetime.now(timezone.utc)
    if not _sync_all_lock.acquire(blocking=False):
        return {
            "skipped": True,
            "reason": "already_running",
            "cooldown_seconds": GROUP_RATE_SYNC_COOLDOWN_SECONDS,
        }

    try:
        if (
            not force
            and _last_sync_started_at
            and now - _last_sync_started_at < timedelta(seconds=GROUP_RATE_SYNC_COOLDOWN_SECONDS)
        ):
            remain_seconds = GROUP_RATE_SYNC_COOLDOWN_SECONDS - int((now - _last_sync_started_at).total_seconds())
            return {
                "skipped": True,
                "reason": "sync_cooldown",
                "cooldown_seconds": max(remain_seconds, 1),
            }
        _last_sync_started_at = now

        return await _sync_all_group_rates_locked(db, force=force)
    finally:
        _sync_all_lock.release()


async def _sync_all_group_rates_locked(db: Session, *, force: bool) -> dict:
    sources = list(
        db.scalars(
            select(DataSource).where(
                DataSource.is_enabled.is_(True),
                DataSource.source_kind == "upstream_rate",
            )
        )
    )
    results: list[dict] = []
    success_count = 0
    failed_count = 0
    skipped_count = 0
    total_groups = 0
    changed_count = 0
    removed_count = 0

    for source in sources:
        source_db = SessionLocal()
        try:
            tracked_source = source_db.get(DataSource, source.id)
            if tracked_source is None:
                continue
            result = await sync_group_rates(source_db, tracked_source, force=force)
            count = int(result.get("count", 0))
            total_groups += count
            changed_count += int(result.get("changed", 0) or 0)
            removed_count += int(result.get("removed", 0) or 0)
            if result.get("skipped"):
                skipped_count += 1
                status_text = "skipped"
            else:
                success_count += 1
                status_text = "success"
            results.append(
                {
                    "data_source_id": source.id,
                    "data_source_name": source.name,
                    "status": status_text,
                    **result,
                }
            )
        except Exception as exc:  # noqa: BLE001
            failed_count += 1
            source_db.rollback()
            results.append(
                {
                    "data_source_id": source.id,
                    "data_source_name": source.name,
                    "status": "failed",
                    "error": str(exc),
                }
            )
        finally:
            source_db.close()

    return {
        "skipped": False,
        "total_sources": len(sources),
        "success_count": success_count,
        "failed_count": failed_count,
        "skipped_count": skipped_count,
        "total_groups": total_groups,
        "changed_count": changed_count,
        "removed_count": removed_count,
        "results": results,
    }
