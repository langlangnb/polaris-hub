from datetime import datetime, timezone
from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Integer, String, and_, cast, desc, func, or_, select, text
from sqlalchemy.orm import Session

from app.api.deps import AdminUser
from app.core.database import get_db
from app.jobs.pool_dispatch import run_pool_auto_recover, run_pool_metrics_refresh, run_pool_source_sync
from app.models.pool import (
    PoolAccountMetricSnapshot,
    PoolAccountSnapshot,
    PoolDbSource,
    PoolDispatchEvent,
    PoolRankingSnapshot,
)
from app.schemas.common import MessageResponse
from app.schemas.pool import (
    PoolAccountDetail,
    PoolAccountListItem,
    PoolAccountListResponse,
    PoolAccountListSummary,
    PoolDashboardSummary,
    PoolDbSourceCreate,
    PoolDbSourceOut,
    PoolDbSourceUpdate,
    PoolDispatchPolicyConfigOut,
    PoolDispatchEventOut,
    PoolDispatchToggleRequest,
    PoolManualRecoverRequest,
    PoolRankingListResponse,
    PoolRankingItem,
    PoolRateBindingCreate,
    PoolRateBindingOut,
    PoolRateBindingUpdate,
    PoolRateMultiplierUpdateRequest,
    PoolSourceTestResult,
)
from app.services.pool_db import PoolDbError, pool_db_client_factory
from app.services.pool_dispatch import AUTO_CIRCUIT_REASON, pool_dispatch_service
from app.services.rate_bindings import rate_binding_service
from app.services.pool_sources import pool_source_service


router = APIRouter(dependencies=[AdminUser])


def get_source_or_404(db: Session, source_id: int) -> PoolDbSource:
    source = pool_source_service.get_source(db, source_id)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="号池数据源不存在")
    return source


def get_snapshot_or_404(db: Session, snapshot_id: int) -> PoolAccountSnapshot:
    snapshot = db.get(PoolAccountSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="号池账号不存在")
    return snapshot


@router.get("/sources", response_model=list[PoolDbSourceOut])
def list_pool_sources(db: Session = Depends(get_db)) -> list[PoolDbSourceOut]:
    return [_serialize_pool_source(db, source) for source in pool_source_service.list_sources(db)]


@router.post("/sources", response_model=PoolDbSourceOut, status_code=status.HTTP_201_CREATED)
def create_pool_source(payload: PoolDbSourceCreate, db: Session = Depends(get_db)) -> PoolDbSourceOut:
    return _serialize_pool_source(db, pool_source_service.create_source(db, payload))


@router.put("/sources/{source_id}", response_model=PoolDbSourceOut)
def update_pool_source(
    source_id: int,
    payload: PoolDbSourceUpdate,
    db: Session = Depends(get_db),
) -> PoolDbSourceOut:
    source = get_source_or_404(db, source_id)
    return _serialize_pool_source(db, pool_source_service.update_source(db, source, payload))


@router.delete("/sources/{source_id}", response_model=MessageResponse)
def delete_pool_source(source_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    source = get_source_or_404(db, source_id)
    pool_source_service.delete_source(db, source)
    return MessageResponse(message="号池数据源已删除")


@router.post("/sources/{source_id}/test-connection", response_model=PoolSourceTestResult)
def test_pool_source_connection(source_id: int, db: Session = Depends(get_db)) -> PoolSourceTestResult:
    source = get_source_or_404(db, source_id)
    try:
        result = pool_source_service.test_connection(db, source)
    except PoolDbError as exc:
        source.health_status = "error"
        source.last_error = str(exc)
        db.add(source)
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PoolSourceTestResult(
        success=True,
        message="远端 PostgreSQL 连接校验通过",
        checked_tables=result.checked_tables,
        checked_columns=result.checked_columns,
    )


@router.post("/sources/{source_id}/sync-now", response_model=dict)
def sync_pool_source_now(source_id: int, db: Session = Depends(get_db)) -> dict:
    source = get_source_or_404(db, source_id)
    return run_pool_source_sync(db, source)


@router.post("/sources/{source_id}/refresh-metrics", response_model=dict)
def refresh_pool_metrics_now(source_id: int, db: Session = Depends(get_db)) -> dict:
    source = get_source_or_404(db, source_id)
    return run_pool_metrics_refresh(db, source)


@router.post("/sources/{source_id}/recover-now", response_model=dict)
def run_pool_recover_now(source_id: int, db: Session = Depends(get_db)) -> dict:
    source = get_source_or_404(db, source_id)
    return run_pool_auto_recover(db, source)


@router.get("/dashboard/summary", response_model=PoolDashboardSummary)
def get_pool_dashboard_summary(db: Session = Depends(get_db)) -> PoolDashboardSummary:
    total_sources = db.scalar(select(func.count(PoolDbSource.id))) or 0
    healthy_sources = db.scalar(
        select(func.count(PoolDbSource.id)).where(PoolDbSource.health_status == "healthy")
    ) or 0
    total_accounts = db.scalar(select(func.count(PoolAccountSnapshot.id))) or 0
    schedulable_accounts = db.scalar(
        select(func.count(PoolAccountSnapshot.id)).where(PoolAccountSnapshot.schedulable.is_(True))
    ) or 0
    warning_accounts = db.scalar(
        select(func.count(PoolAccountMetricSnapshot.id)).where(
            PoolAccountMetricSnapshot.capacity_status.in_(["warning", "tight"])
        )
    ) or 0
    circuit_open_accounts = db.scalar(
        select(func.count(PoolAccountMetricSnapshot.id)).where(
            PoolAccountMetricSnapshot.capacity_status == "circuit_open"
        )
    ) or 0
    manual_disabled_accounts = db.scalar(
        select(func.count(PoolAccountMetricSnapshot.id)).where(
            PoolAccountMetricSnapshot.capacity_status == "manual_disabled"
        )
    ) or 0
    return PoolDashboardSummary(
        total_sources=int(total_sources),
        healthy_sources=int(healthy_sources),
        total_accounts=int(total_accounts),
        schedulable_accounts=int(schedulable_accounts),
        warning_accounts=int(warning_accounts),
        circuit_open_accounts=int(circuit_open_accounts),
        manual_disabled_accounts=int(manual_disabled_accounts),
    )


@router.get("/accounts", response_model=PoolAccountListResponse)
def list_pool_accounts(
    db: Session = Depends(get_db),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    source_id: int | None = None,
    keyword: str | None = None,
    platform: str | None = None,
    capacity_status: str | None = None,
    schedulable: bool | None = None,
    group: str | None = None,
    has_error: bool | None = None,
    slow_only: bool = False,
    sort_by: str = "avg_first_token_ms_10",
    sort_order: str = "desc",
) -> PoolAccountListResponse:
    stmt = (
        select(
            PoolAccountSnapshot,
            PoolAccountMetricSnapshot,
            PoolDbSource.name.label("source_name"),
        )
        .join(PoolDbSource, PoolDbSource.id == PoolAccountSnapshot.pool_db_source_id)
        .outerjoin(
            PoolAccountMetricSnapshot,
            PoolAccountMetricSnapshot.pool_account_snapshot_id == PoolAccountSnapshot.id,
        )
    )
    filters = []
    if source_id is not None:
        filters.append(PoolAccountSnapshot.pool_db_source_id == source_id)
    if keyword:
        pattern = f"%{keyword}%"
        filters.append(
            or_(
                PoolAccountSnapshot.name.ilike(pattern),
                PoolDbSource.name.ilike(pattern),
                PoolAccountSnapshot.platform.ilike(pattern),
                PoolAccountSnapshot.error_message.ilike(pattern),
            )
        )
    if platform:
        filters.append(PoolAccountSnapshot.platform == platform)
    if capacity_status:
        filters.append(PoolAccountMetricSnapshot.capacity_status == capacity_status)
    if schedulable is not None:
        filters.append(PoolAccountSnapshot.schedulable.is_(schedulable))
    if group:
        group_pattern = f"%{group}%"
        filters.append(cast(PoolAccountSnapshot.group_names_json, String).ilike(group_pattern))
    if has_error is True:
        filters.append(
            or_(
                func.coalesce(PoolAccountSnapshot.error_message, "") != "",
                PoolAccountSnapshot.status.in_(["error", "disabled", "invalid"]),
            )
        )
    elif has_error is False:
        filters.append(
            and_(
                func.coalesce(PoolAccountSnapshot.error_message, "") == "",
                ~PoolAccountSnapshot.status.in_(["error", "disabled", "invalid"]),
            )
        )
    if slow_only:
        filters.append(
            or_(
                PoolAccountMetricSnapshot.slow_over_20s_count_10 > 0,
                PoolAccountMetricSnapshot.avg_first_token_ms_10 > 10000,
            )
        )
    if filters:
        stmt = stmt.where(and_(*filters))

    count_stmt = (
        select(func.count(PoolAccountSnapshot.id))
        .join(PoolDbSource, PoolDbSource.id == PoolAccountSnapshot.pool_db_source_id)
        .outerjoin(
            PoolAccountMetricSnapshot,
            PoolAccountMetricSnapshot.pool_account_snapshot_id == PoolAccountSnapshot.id,
        )
    )
    if filters:
        count_stmt = count_stmt.where(and_(*filters))
    total = int(db.scalar(count_stmt) or 0)
    summary = _build_pool_account_list_summary(db, filters)

    sort_columns = {
        "name": PoolAccountSnapshot.name,
        "platform": PoolAccountSnapshot.platform,
        "rate_multiplier": PoolAccountSnapshot.rate_multiplier,
        "last_used_at": PoolAccountSnapshot.last_used_at,
        "avg_first_token_ms_10": PoolAccountMetricSnapshot.avg_first_token_ms_10,
        "slow_over_20s_count_10": PoolAccountMetricSnapshot.slow_over_20s_count_10,
        "actual_cost_1d": PoolAccountMetricSnapshot.actual_cost_1d,
        "actual_cost_7d": PoolAccountMetricSnapshot.actual_cost_7d,
        "dispatch_score": PoolAccountMetricSnapshot.dispatch_score,
        "dispatch_weight": PoolAccountMetricSnapshot.dispatch_weight,
    }
    order_column = sort_columns.get(sort_by, PoolAccountMetricSnapshot.avg_first_token_ms_10)
    ordering = desc(order_column) if sort_order == "desc" else order_column.asc()
    rows = db.execute(
        stmt.order_by(order_column.is_(None).asc(), ordering, desc(PoolAccountSnapshot.id))
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    items = [
        PoolAccountListItem.model_validate(_serialize_pool_account(snapshot, metric, source_name))
        for snapshot, metric, source_name in rows
    ]
    total_pages = ceil(total / page_size) if total else 0
    return PoolAccountListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        summary=summary,
    )


@router.get("/accounts/{snapshot_id}", response_model=PoolAccountDetail)
def get_pool_account_detail(snapshot_id: int, db: Session = Depends(get_db)) -> PoolAccountDetail:
    snapshot = get_snapshot_or_404(db, snapshot_id)
    source = get_source_or_404(db, snapshot.pool_db_source_id)
    metric = db.scalar(
        select(PoolAccountMetricSnapshot).where(
            PoolAccountMetricSnapshot.pool_account_snapshot_id == snapshot.id
        )
    )
    recent_usage = pool_dispatch_service.load_recent_usage_from_metric(metric)
    return PoolAccountDetail.model_validate(
        {
            **_serialize_pool_account(snapshot, metric, source.name),
            "recent_usage": [item.model_dump() for item in recent_usage],
        }
    )


@router.post("/accounts/{snapshot_id}/dispatch", response_model=PoolAccountListItem)
def toggle_pool_account_dispatch(
    snapshot_id: int,
    payload: PoolDispatchToggleRequest,
    db: Session = Depends(get_db),
    admin_username: str = AdminUser,
) -> PoolAccountListItem:
    snapshot = get_snapshot_or_404(db, snapshot_id)
    source = get_source_or_404(db, snapshot.pool_db_source_id)
    try:
        snapshot = pool_dispatch_service.update_dispatch_toggle(
            db,
            snapshot,
            source,
            schedulable=payload.schedulable,
            actor=admin_username,
            reason=payload.reason,
        )
    except PoolDbError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    metric = db.scalar(
        select(PoolAccountMetricSnapshot).where(
            PoolAccountMetricSnapshot.pool_account_snapshot_id == snapshot.id
        )
    )
    return PoolAccountListItem.model_validate(_serialize_pool_account(snapshot, metric, source.name))


@router.post("/accounts/{snapshot_id}/rate-multiplier", response_model=PoolAccountListItem)
def update_pool_account_rate_multiplier(
    snapshot_id: int,
    payload: PoolRateMultiplierUpdateRequest,
    db: Session = Depends(get_db),
    admin_username: str = AdminUser,
) -> PoolAccountListItem:
    snapshot = get_snapshot_or_404(db, snapshot_id)
    source = get_source_or_404(db, snapshot.pool_db_source_id)
    try:
        snapshot = pool_dispatch_service.update_rate_multiplier(
            db,
            snapshot,
            source,
            rate_multiplier=payload.rate_multiplier,
            actor=admin_username,
            reason=payload.reason,
        )
    except PoolDbError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    metric = db.scalar(
        select(PoolAccountMetricSnapshot).where(
            PoolAccountMetricSnapshot.pool_account_snapshot_id == snapshot.id
        )
    )
    return PoolAccountListItem.model_validate(_serialize_pool_account(snapshot, metric, source.name))


@router.post("/accounts/{snapshot_id}/recover", response_model=PoolAccountListItem)
def manual_recover_pool_account(
    snapshot_id: int,
    payload: PoolManualRecoverRequest,
    db: Session = Depends(get_db),
    admin_username: str = AdminUser,
) -> PoolAccountListItem:
    snapshot = get_snapshot_or_404(db, snapshot_id)
    source = get_source_or_404(db, snapshot.pool_db_source_id)
    try:
        snapshot = pool_dispatch_service.manual_recover(
            db,
            snapshot,
            source,
            actor=admin_username,
            reason=payload.reason,
        )
    except PoolDbError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    metric = db.scalar(
        select(PoolAccountMetricSnapshot).where(
            PoolAccountMetricSnapshot.pool_account_snapshot_id == snapshot.id
        )
    )
    return PoolAccountListItem.model_validate(_serialize_pool_account(snapshot, metric, source.name))


@router.get("/rankings/first-token", response_model=PoolRankingListResponse)
def get_pool_rankings(
    db: Session = Depends(get_db),
    source_id: int | None = None,
    sort_order: str = "asc",
    sort_mode: str = Query(default="speed"),
    window_hours: int = Query(default=1, ge=1, le=168),
) -> PoolRankingListResponse:
    stmt = (
        select(PoolAccountSnapshot, PoolAccountMetricSnapshot, PoolDbSource, PoolRankingSnapshot)
        .join(PoolDbSource, PoolDbSource.id == PoolAccountSnapshot.pool_db_source_id)
        .outerjoin(
            PoolAccountMetricSnapshot,
            PoolAccountMetricSnapshot.pool_account_snapshot_id == PoolAccountSnapshot.id,
        )
        .outerjoin(
            PoolRankingSnapshot,
            and_(
                PoolRankingSnapshot.pool_account_snapshot_id == PoolAccountSnapshot.id,
                PoolRankingSnapshot.window_hours == window_hours,
            ),
        )
    )
    if source_id is not None:
        stmt = stmt.where(PoolAccountSnapshot.pool_db_source_id == source_id)
    if sort_mode == "weight":
        weight_column = PoolAccountMetricSnapshot.dispatch_weight
        score_column = PoolAccountMetricSnapshot.dispatch_score
        weight_order = weight_column.asc() if sort_order == "asc" else desc(weight_column)
        score_order = score_column.asc() if sort_order == "asc" else desc(score_column)
        rows = db.execute(
            stmt.order_by(
                weight_column.is_(None).asc(),
                weight_order,
                score_column.is_(None).asc(),
                score_order,
            )
        ).all()
    else:
        avg_column = PoolRankingSnapshot.avg_first_token_ms_10
        max_column = PoolRankingSnapshot.max_first_token_ms_10
        avg_order = avg_column.asc() if sort_order == "asc" else desc(avg_column)
        max_order = max_column.asc() if sort_order == "asc" else desc(max_column)
        rows = db.execute(
            stmt.order_by(
                avg_column.is_(None).asc(),
                avg_order,
                max_column.is_(None).asc(),
                max_order,
            )
        ).all()
    ranking_items: list[PoolRankingItem] = []
    snapshot_times: list[datetime] = []
    for snapshot, metric, row_source, ranking in rows:
        if ranking is not None and ranking.captured_at is not None:
            snapshot_times.append(ranking.captured_at)
        raw_payload = snapshot.raw_payload_json or {}
        dispatch_meta = raw_payload.get("_dispatch_meta", {}) if isinstance(raw_payload, dict) else {}
        base_priority = dispatch_meta.get("base_priority")
        ranking_items.append(
            PoolRankingItem(
                account_id=snapshot.id,
                snapshot_id=snapshot.id,
                source_name=row_source.name,
                account_name=snapshot.name,
                platform=snapshot.platform,
                priority=snapshot.priority,
                base_priority=int(base_priority) if base_priority is not None else snapshot.priority,
                priority_penalty_level=int(dispatch_meta.get("priority_penalty_level") or 0),
                priority_penalty_value=int(dispatch_meta.get("priority_penalty_value") or 0),
                priority_recover_at=dispatch_meta.get("priority_recover_at"),
                is_priority_degraded=bool(int(dispatch_meta.get("priority_penalty_level") or 0) > 0),
                groups=list(snapshot.group_names_json or []),
                avg_first_token_ms_10=float(ranking.avg_first_token_ms_10)
                if ranking and ranking.avg_first_token_ms_10 is not None
                else None,
                max_first_token_ms_10=ranking.max_first_token_ms_10 if ranking else None,
                slow_over_20s_count_10=ranking.slow_over_20s_count_10 if ranking else 0,
                latest_first_token_ms=ranking.latest_first_token_ms if ranking else None,
                latest_used_at=ranking.latest_used_at if ranking else None,
                actual_cost_1d=float(metric.actual_cost_1d or 0) if metric else 0,
                actual_cost_7d=float(metric.actual_cost_7d or 0) if metric else 0,
                recent_first_token_values=list(ranking.recent_first_token_values_json or [])
                if ranking and ranking.recent_first_token_values_json
                else [],
                speed_score=float(metric.speed_score) if metric and metric.speed_score is not None else None,
                stability_score=float(metric.stability_score)
                if metric and metric.stability_score is not None
                else None,
                capacity_score=float(metric.capacity_score)
                if metric and metric.capacity_score is not None
                else None,
                cost_score=float(metric.cost_score) if metric and metric.cost_score is not None else None,
                priority_score=float(metric.priority_score)
                if metric and metric.priority_score is not None
                else None,
                maturity_score=float(metric.maturity_score)
                if metric and metric.maturity_score is not None
                else None,
                dispatch_score=float(metric.dispatch_score)
                if metric and metric.dispatch_score is not None
                else None,
                dispatch_weight=float(metric.dispatch_weight or 0) if metric else 0,
                is_dispatch_eligible=bool(metric.is_dispatch_eligible) if metric else True,
                dispatch_block_reason=metric.dispatch_block_reason if metric else None,
            )
        )

    if sort_mode == "weight" and sort_order == "desc":
        ranking_items.sort(
            key=lambda item: (
                item.dispatch_weight is None,
                -(item.dispatch_weight or 0),
                -(item.dispatch_score or 0),
            )
        )
    elif sort_mode == "weight":
        ranking_items.sort(
            key=lambda item: (
                item.dispatch_weight is None,
                item.dispatch_weight or float("inf"),
                item.dispatch_score or float("inf"),
            )
        )
    elif sort_order == "desc":
        ranking_items.sort(
            key=lambda item: (
                item.avg_first_token_ms_10 is None,
                -(item.avg_first_token_ms_10 or 0),
                -(item.max_first_token_ms_10 or 0),
            )
        )
    else:
        ranking_items.sort(
            key=lambda item: (
                item.avg_first_token_ms_10 is None,
                item.avg_first_token_ms_10 or float("inf"),
                item.max_first_token_ms_10 or float("inf"),
            )
        )
    snapshot_at = max(snapshot_times) if snapshot_times else None
    return PoolRankingListResponse(
        items=ranking_items,
        window_hours=window_hours,
        snapshot_at=snapshot_at,
        updated_at=snapshot_at,
    )


@router.get("/events", response_model=list[PoolDispatchEventOut])
def list_pool_events(
    db: Session = Depends(get_db),
    source_id: int | None = None,
    event_type: str | None = None,
) -> list[PoolDispatchEventOut]:
    stmt = (
        select(
            PoolDispatchEvent,
            PoolDbSource.name.label("source_name"),
            PoolAccountSnapshot.name.label("account_name"),
        )
        .join(PoolDbSource, PoolDbSource.id == PoolDispatchEvent.pool_db_source_id)
        .outerjoin(
            PoolAccountSnapshot,
            PoolAccountSnapshot.id == PoolDispatchEvent.pool_account_snapshot_id,
        )
    )
    if source_id is not None:
        stmt = stmt.where(PoolDispatchEvent.pool_db_source_id == source_id)
    if event_type:
        stmt = stmt.where(PoolDispatchEvent.event_type == event_type)
    rows = db.execute(stmt.order_by(desc(PoolDispatchEvent.happened_at)).limit(300)).all()
    return [
        PoolDispatchEventOut.model_validate(
            {
                **event.__dict__,
                "source_name": source_name,
                "account_name": account_name,
            }
        )
        for event, source_name, account_name in rows
    ]


@router.get("/rate-bindings", response_model=list[PoolRateBindingOut])
def list_pool_rate_bindings(db: Session = Depends(get_db)) -> list[PoolRateBindingOut]:
    return [PoolRateBindingOut.model_validate(rate_binding_service.describe_binding(db, binding)) for binding in rate_binding_service.list_bindings(db)]


@router.post("/rate-bindings", response_model=PoolRateBindingOut, status_code=status.HTTP_201_CREATED)
def create_pool_rate_binding(payload: PoolRateBindingCreate, db: Session = Depends(get_db)) -> PoolRateBindingOut:
    try:
        binding = rate_binding_service.create_binding(db, payload)
        if binding.is_enabled:
            binding = rate_binding_service.apply_binding_now(db, binding, actor="system")
    except PoolDbError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PoolRateBindingOut.model_validate(rate_binding_service.describe_binding(db, binding))


@router.put("/rate-bindings/{binding_id}", response_model=PoolRateBindingOut)
def update_pool_rate_binding(
    binding_id: int,
    payload: PoolRateBindingUpdate,
    db: Session = Depends(get_db),
) -> PoolRateBindingOut:
    binding = rate_binding_service.get_binding(db, binding_id)
    if binding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="绑定不存在")
    try:
        binding = rate_binding_service.update_binding(db, binding, payload)
        if binding.is_enabled:
            binding = rate_binding_service.apply_binding_now(db, binding, actor="system")
    except PoolDbError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PoolRateBindingOut.model_validate(rate_binding_service.describe_binding(db, binding))


@router.delete("/rate-bindings/{binding_id}", response_model=MessageResponse)
def delete_pool_rate_binding(binding_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    binding = rate_binding_service.get_binding(db, binding_id)
    if binding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="绑定不存在")
    rate_binding_service.delete_binding(db, binding)
    return MessageResponse(message="绑定已删除")


@router.post("/rate-bindings/{binding_id}/apply", response_model=PoolRateBindingOut)
def apply_pool_rate_binding(
    binding_id: int,
    db: Session = Depends(get_db),
) -> PoolRateBindingOut:
    binding = rate_binding_service.get_binding(db, binding_id)
    if binding is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="绑定不存在")
    try:
        binding = rate_binding_service.apply_binding_now(db, binding, actor="system")
    except PoolDbError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return PoolRateBindingOut.model_validate(rate_binding_service.describe_binding(db, binding))


def _load_first_token_window_stats(
    source: PoolDbSource,
    remote_account_ids: list[int],
    window_hours: int,
) -> dict[int, dict]:
    if not remote_account_ids:
        return {}

    with pool_db_client_factory.connect(source) as connection:
        rows = connection.execute(
            text(
                """
                with ranked_usage as (
                  select
                    account_id,
                    created_at,
                    first_token_ms,
                    row_number() over (
                      partition by account_id
                      order by created_at desc
                    ) as rn
                  from usage_logs
                  where account_id = any(:account_ids)
                    and first_token_ms is not null
                    and created_at >= now() - (:window_hours * interval '1 hour')
                )
                select account_id, created_at, first_token_ms
                from ranked_usage
                where rn <= 10
                order by account_id, created_at desc
                """
            ),
            {"account_ids": remote_account_ids, "window_hours": window_hours},
        ).mappings()

        grouped: dict[int, list[dict]] = {}
        for row in rows:
            grouped.setdefault(int(row["account_id"]), []).append(dict(row))

    stats: dict[int, dict] = {}
    for account_id, usage_rows in grouped.items():
        values = [int(row["first_token_ms"]) for row in usage_rows]
        if not values:
            continue
        stats[account_id] = {
            "avg_first_token_ms_10": sum(values) / len(values),
            "max_first_token_ms_10": max(values),
            "slow_over_20s_count_10": sum(1 for value in values if value > 20000),
            "latest_first_token_ms": values[0],
            "latest_used_at": usage_rows[0]["created_at"],
            "recent_first_token_values": values,
        }
    return stats


def _build_pool_account_list_summary(db: Session, filters: list) -> PoolAccountListSummary:
    stmt = (
        select(
            func.count(PoolAccountSnapshot.id).label("total"),
            func.sum(cast(PoolAccountSnapshot.schedulable, Integer)).label("schedulable"),
            func.sum(
                cast(
                    PoolAccountMetricSnapshot.capacity_status.in_(["warning", "tight"]),
                    Integer,
                )
            ).label("warning"),
            func.sum(
                cast(PoolAccountMetricSnapshot.capacity_status == "circuit_open", Integer)
            ).label("circuit_open"),
            func.sum(
                cast(PoolAccountMetricSnapshot.capacity_status == "manual_disabled", Integer)
            ).label("manual_disabled"),
            func.avg(PoolAccountMetricSnapshot.avg_first_token_ms_10).label("avg_first_token_ms"),
            func.sum(
                cast(
                    or_(
                        PoolAccountMetricSnapshot.slow_over_20s_count_10 > 0,
                        PoolAccountMetricSnapshot.avg_first_token_ms_10 > 10000,
                    ),
                    Integer,
                )
            ).label("slow_accounts"),
        )
        .select_from(PoolAccountSnapshot)
        .join(PoolDbSource, PoolDbSource.id == PoolAccountSnapshot.pool_db_source_id)
        .outerjoin(
            PoolAccountMetricSnapshot,
            PoolAccountMetricSnapshot.pool_account_snapshot_id == PoolAccountSnapshot.id,
        )
    )
    if filters:
        stmt = stmt.where(and_(*filters))
    row = db.execute(stmt).one()
    return PoolAccountListSummary(
        total=int(row.total or 0),
        schedulable=int(row.schedulable or 0),
        warning=int(row.warning or 0),
        circuit_open=int(row.circuit_open or 0),
        manual_disabled=int(row.manual_disabled or 0),
        avg_first_token_ms=float(row.avg_first_token_ms) if row.avg_first_token_ms is not None else None,
        slow_accounts=int(row.slow_accounts or 0),
    )


def _serialize_pool_account(
    snapshot: PoolAccountSnapshot,
    metric: PoolAccountMetricSnapshot | None,
    source_name: str | None,
) -> dict:
    raw_payload = snapshot.raw_payload_json or {}
    dispatch_meta = raw_payload.get("_dispatch_meta", {}) if isinstance(raw_payload, dict) else {}
    base_priority = dispatch_meta.get("base_priority")
    priority_recover_at = dispatch_meta.get("priority_recover_at")
    is_priority_degraded = bool(int(dispatch_meta.get("priority_penalty_level") or 0) > 0)
    legacy_auto_circuit = _is_legacy_auto_circuit_snapshot(snapshot)
    schedulable = snapshot.schedulable
    temp_unschedulable_until = snapshot.temp_unschedulable_until
    temp_unschedulable_reason = snapshot.temp_unschedulable_reason
    capacity_status = metric.capacity_status if metric else "healthy"
    dispatch_score = float(metric.dispatch_score) if metric and metric.dispatch_score is not None else None
    dispatch_weight = float(metric.dispatch_weight) if metric and metric.dispatch_weight is not None else None
    is_dispatch_eligible = bool(metric.is_dispatch_eligible) if metric else None
    dispatch_block_reason = metric.dispatch_block_reason if metric else None
    stale_manual_disabled_metric = bool(
        metric
        and schedulable
        and not legacy_auto_circuit
        and (
            metric.capacity_status == "manual_disabled"
            or metric.dispatch_block_reason == "manual_disabled"
        )
    )
    if legacy_auto_circuit:
        schedulable = True
        temp_unschedulable_until = None
        temp_unschedulable_reason = None
        capacity_status = _derive_pool_capacity_status(
            snapshot,
            metric,
            schedulable=True,
            is_priority_degraded=is_priority_degraded,
        )
        dispatch_score = None
        dispatch_weight = None
        if is_priority_degraded:
            is_dispatch_eligible = True
            dispatch_block_reason = "priority_degraded"
        else:
            is_dispatch_eligible = None
            dispatch_block_reason = None
    elif stale_manual_disabled_metric:
        capacity_status = _derive_pool_capacity_status(
            snapshot,
            metric,
            schedulable=schedulable,
            is_priority_degraded=is_priority_degraded,
        )
        dispatch_score = None
        dispatch_weight = None
        is_dispatch_eligible = None
        dispatch_block_reason = None
    return {
        "id": snapshot.id,
        "pool_db_source_id": snapshot.pool_db_source_id,
        "remote_account_id": snapshot.remote_account_id,
        "name": snapshot.name,
        "platform": snapshot.platform,
        "type": snapshot.type,
        "status": snapshot.status,
        "schedulable": schedulable,
        "rate_multiplier": float(snapshot.rate_multiplier),
        "priority": snapshot.priority,
        "base_priority": int(base_priority) if base_priority is not None else snapshot.priority,
        "priority_penalty_level": int(dispatch_meta.get("priority_penalty_level") or 0),
        "priority_penalty_value": int(dispatch_meta.get("priority_penalty_value") or 0),
        "priority_recover_at": priority_recover_at,
        "is_priority_degraded": is_priority_degraded,
        "concurrency": snapshot.concurrency,
        "load_factor": snapshot.load_factor,
        "group_names_json": list(snapshot.group_names_json or []),
        "last_used_at": snapshot.last_used_at,
        "expires_at": snapshot.expires_at,
        "rate_limited_at": snapshot.rate_limited_at,
        "rate_limit_reset_at": snapshot.rate_limit_reset_at,
        "overload_until": snapshot.overload_until,
        "temp_unschedulable_until": temp_unschedulable_until,
        "temp_unschedulable_reason": temp_unschedulable_reason,
        "error_message": snapshot.error_message,
        "synced_at": snapshot.synced_at,
        "source_name": source_name,
        "avg_first_token_ms_10": float(metric.avg_first_token_ms_10)
        if metric and metric.avg_first_token_ms_10 is not None
        else None,
        "max_first_token_ms_10": metric.max_first_token_ms_10 if metric else None,
        "slow_over_20s_count_10": metric.slow_over_20s_count_10 if metric else 0,
        "latest_first_token_ms": metric.latest_first_token_ms if metric else None,
        "usage_count_1d": metric.usage_count_1d if metric else 0,
        "actual_cost_1d": float(metric.actual_cost_1d or 0) if metric else 0,
        "actual_cost_7d": float(metric.actual_cost_7d or 0) if metric else 0,
        "speed_score": float(metric.speed_score) if metric and metric.speed_score is not None else None,
        "stability_score": float(metric.stability_score)
        if metric and metric.stability_score is not None
        else None,
        "capacity_score": float(metric.capacity_score)
        if metric and metric.capacity_score is not None
        else None,
        "cost_score": float(metric.cost_score) if metric and metric.cost_score is not None else None,
        "priority_score": float(metric.priority_score)
        if metric and metric.priority_score is not None
        else None,
        "maturity_score": float(metric.maturity_score)
        if metric and metric.maturity_score is not None
        else None,
        "dispatch_score": dispatch_score,
        "dispatch_weight": dispatch_weight,
        "is_dispatch_eligible": is_dispatch_eligible,
        "dispatch_block_reason": dispatch_block_reason,
        "capacity_status": capacity_status,
        "circuit_status": metric.circuit_status if metric else "open",
    }


def _is_legacy_auto_circuit_snapshot(snapshot: PoolAccountSnapshot) -> bool:
    raw_payload = snapshot.raw_payload_json or {}
    raw_reason = raw_payload.get("temp_unschedulable_reason") if isinstance(raw_payload, dict) else None
    return snapshot.temp_unschedulable_reason == AUTO_CIRCUIT_REASON or raw_reason == AUTO_CIRCUIT_REASON


def _ensure_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _derive_pool_capacity_status(
    snapshot: PoolAccountSnapshot,
    metric: PoolAccountMetricSnapshot | None,
    *,
    schedulable: bool,
    is_priority_degraded: bool,
) -> str:
    now = datetime.now(timezone.utc)
    expires_at = _ensure_aware(snapshot.expires_at)
    rate_limit_reset_at = _ensure_aware(snapshot.rate_limit_reset_at)
    overload_until = _ensure_aware(snapshot.overload_until)

    if expires_at and expires_at <= now:
        return "expired"
    if is_priority_degraded:
        return "circuit_open"
    if rate_limit_reset_at and rate_limit_reset_at > now:
        return "rate_limited"
    if overload_until and overload_until > now:
        return "overloaded"
    if not schedulable:
        return "manual_disabled"
    if metric and metric.slow_over_20s_count_10 >= 4:
        return "warning"
    if metric and ((metric.avg_first_token_ms_10 or 0) > 10000 or metric.slow_over_20s_count_10 > 0):
        return "tight"
    return "healthy"


def _serialize_pool_source(db: Session, source: PoolDbSource) -> PoolDbSourceOut:
    policy = pool_source_service.get_source_policy(db, source.id)
    return PoolDbSourceOut.model_validate(
        {
            "id": source.id,
            "name": source.name,
            "platform": source.platform,
            "host": source.host,
            "port": source.port,
            "dbname": source.dbname,
            "username": source.username,
            "sslmode": source.sslmode,
            "connect_timeout_seconds": source.connect_timeout_seconds,
            "is_enabled": source.is_enabled,
            "health_status": source.health_status,
            "last_connected_at": source.last_connected_at,
            "last_sync_at": source.last_sync_at,
            "last_error": source.last_error,
            "created_at": source.created_at,
            "updated_at": source.updated_at,
            "default_policy": PoolDispatchPolicyConfigOut.model_validate(policy).model_dump(),
        }
    )
