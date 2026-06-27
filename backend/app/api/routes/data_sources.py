import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import AdminUser
from app.core.database import get_db
from app.jobs.customer_sync import sync_own_customers
from app.jobs.group_rate_sync import sync_group_rates
from app.jobs.source_balance_sync import sync_source_balance_once
from app.models.data_source import DataSource
from app.models.sync_log import SyncLog
from app.schemas.common import MessageResponse
from app.schemas.data_source import (
    DataSourceBalanceOut,
    DataSourceCreate,
    DataSourceOut,
    DataSourceTestLoginResult,
    DataSourceUpdate,
)
from app.schemas.sync_log import SyncLogOut
from app.services.auth_session import auth_session_provider
from app.services.data_sources import data_source_service
from app.services.source_balance import SourceBalanceResult, source_balance_service


router = APIRouter(dependencies=[AdminUser])


class BalanceBatchRequest(BaseModel):
    source_ids: list[int]
    force_refresh: bool = False


def _balance_error_status(error: Exception) -> str:
    message = source_balance_service.format_error(error)
    return "timeout" if message.startswith("余额请求超时") else "error"


def build_balance_row(
    source_id: int,
    result: SourceBalanceResult | None = None,
    *,
    source: DataSource | None = None,
    balance_sync_meta: dict | None = None,
    cached: bool = False,
    stale: bool = False,
    status: str = "idle",
    message: str | None = None,
) -> DataSourceBalanceOut:
    balance_sync_meta = balance_sync_meta or {}
    return DataSourceBalanceOut(
        data_source_id=source_id,
        realtime_balance=result.amount if result else None,
        realtime_balance_unit=result.unit if result else None,
        realtime_balance_raw=float(result.raw_value) if result and result.raw_value is not None else None,
        balance_updated_at=source.cached_balance_updated_at if source else None,
        balance_sync_status=balance_sync_meta.get("balance_sync_status", "idle"),
        balance_sync_started_at=balance_sync_meta.get("balance_sync_started_at"),
        balance_sync_finished_at=balance_sync_meta.get("balance_sync_finished_at"),
        balance_sync_error=balance_sync_meta.get("balance_sync_error"),
        cached=cached,
        stale=stale,
        status=status,
        message=message,
        health_status=source.health_status if source else None,
        last_error=source.last_error if source else None,
    )


def build_cached_source_balance_row(
    source: DataSource,
    *,
    balance_sync_meta: dict | None = None,
    status: str,
    message: str | None = None,
) -> DataSourceBalanceOut:
    cached = source_balance_service.get_display_cached_balance(source)
    stale = source_balance_service.is_display_balance_stale(source) if cached is not None else False
    return build_balance_row(
        source.id,
        cached,
        source=source,
        balance_sync_meta=balance_sync_meta,
        cached=cached is not None,
        stale=stale,
        status=status,
        message=message,
    )


def get_source_or_404(db: Session, source_id: int) -> DataSource:
    source = data_source_service.get_source(db, source_id, include_credential=True)
    if source is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="数据源不存在")
    return source


def _persist_successful_balance(
    db: Session,
    source: DataSource,
    result: SourceBalanceResult,
    *,
    balance_sync_meta: dict | None = None,
) -> DataSourceBalanceOut:
    source_balance_service.persist_balance_snapshot(db, source, result)
    if source.last_error or source.health_status != "healthy":
        source.health_status = "healthy"
        source.last_error = None
        db.add(source)
    db.commit()
    db.refresh(source)
    effective_balance_sync_meta = {
        **(balance_sync_meta or {}),
        "balance_sync_status": "success",
        "balance_sync_finished_at": source.cached_balance_updated_at,
        "balance_sync_error": None,
    }
    return build_balance_row(
        source.id,
        result,
        source=source,
        balance_sync_meta=effective_balance_sync_meta,
        status="ok",
    )


def _build_error_fallback_row(
    db: Session,
    source_id: int,
    source: DataSource,
    error: Exception,
    balance_sync_meta: dict | None = None,
) -> DataSourceBalanceOut:
    source_balance_service.persist_error_state(db, source, error)
    db.refresh(source)
    error_message = source_balance_service.format_error(error)
    effective_balance_sync_meta = {
        **(balance_sync_meta or {}),
        "balance_sync_status": "failed",
        "balance_sync_error": error_message,
    }

    stale = source_balance_service.get_stale_cached_balance(source_id, source)
    if stale is not None:
        return build_balance_row(
            source_id,
            stale,
            source=source,
            balance_sync_meta=effective_balance_sync_meta,
            cached=True,
            stale=True,
            status="stale",
            message=f"{error_message}；已回退到旧缓存",
        )

    persisted = source_balance_service.get_persisted_cached_balance(source)
    if persisted is not None:
        return build_balance_row(
            source_id,
            persisted,
            source=source,
            balance_sync_meta=effective_balance_sync_meta,
            cached=True,
            stale=True,
            status="stale",
            message=f"{error_message}；已回退到数据库缓存",
        )

    return build_balance_row(
        source_id,
        source=source,
        balance_sync_meta=effective_balance_sync_meta,
        status=_balance_error_status(error),
        message=error_message,
    )


@router.get("", response_model=list[DataSourceOut])
def list_sources(db: Session = Depends(get_db)) -> list[dict]:
    return data_source_service.list_sources_serialized(db, include_credential=True)


@router.post("", response_model=DataSourceOut, status_code=status.HTTP_201_CREATED)
def create_source(payload: DataSourceCreate, db: Session = Depends(get_db)) -> dict:
    source = data_source_service.create_source(db, payload)
    return data_source_service.get_source_serialized(db, source)


@router.get("/{source_id}", response_model=DataSourceOut)
def get_source(source_id: int, db: Session = Depends(get_db)) -> dict:
    return data_source_service.get_source_serialized(db, get_source_or_404(db, source_id))


@router.put("/{source_id}", response_model=DataSourceOut)
def update_source(source_id: int, payload: DataSourceUpdate, db: Session = Depends(get_db)) -> dict:
    source = get_source_or_404(db, source_id)
    updated = data_source_service.update_source(db, source, payload)
    return data_source_service.get_source_serialized(db, updated)


@router.delete("/{source_id}", response_model=MessageResponse)
def delete_source(source_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    source = get_source_or_404(db, source_id)
    data_source_service.delete_source(db, source)
    return MessageResponse(message="数据源已删除")


@router.post("/{source_id}/test-login", response_model=DataSourceTestLoginResult)
async def test_login(source_id: int, db: Session = Depends(get_db)) -> DataSourceTestLoginResult:
    source = get_source_or_404(db, source_id)
    success, auth_mode, message = await data_source_service.test_login(db, source)
    return DataSourceTestLoginResult(success=success, auth_mode=auth_mode, message=message)


@router.post("/{source_id}/refresh-auth", response_model=MessageResponse)
async def refresh_auth(source_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    source = get_source_or_404(db, source_id)
    await data_source_service.test_login(db, source)
    source_balance_service.clear_cached_balance(source.id)
    return MessageResponse(message="登录态已刷新")


@router.post("/{source_id}/sync-now", response_model=dict)
async def sync_now(source_id: int, db: Session = Depends(get_db)) -> dict:
    source = get_source_or_404(db, source_id)
    source_balance_service.clear_cached_balance(source.id)
    if source.source_kind == "own_customer":
        return await sync_own_customers(db, source)
    return await sync_group_rates(db, source)


@router.post("/balances", response_model=list[DataSourceBalanceOut])
async def get_source_balances(
    payload: BalanceBatchRequest,
    db: Session = Depends(get_db),
) -> list[DataSourceBalanceOut]:
    source_ids = list(dict.fromkeys(payload.source_ids[:20]))
    if not source_ids:
        return []

    source_map = {
        source.id: source
        for source in data_source_service.list_sources_by_ids(db, source_ids, include_credential=True)
    }
    balance_sync_meta_map = data_source_service.latest_balance_sync_meta_by_source(db, source_ids)
    rows: list[DataSourceBalanceOut] = []
    fetch_jobs: list[tuple[int, DataSource, dict]] = []

    for source_id in source_ids:
        source = source_map.get(source_id)
        balance_sync_meta = balance_sync_meta_map.get(source_id)
        if source is None:
            rows.append(build_balance_row(source_id, status="not_found", message="数据源不存在"))
            continue
        if not source.is_enabled:
            rows.append(
                build_balance_row(
                    source_id,
                    source=source,
                    balance_sync_meta=balance_sync_meta,
                    status="disabled",
                    message="数据源已停用",
                )
            )
            continue
        if source.credential is None:
            rows.append(
                build_cached_source_balance_row(
                    source,
                    balance_sync_meta=balance_sync_meta,
                    status="missing_credential",
                    message="未配置账号密码或手动认证参数",
                )
            )
            continue

        if not payload.force_refresh:
            cached = source_balance_service.get_display_cached_balance(source)
            cached_is_stale = source_balance_service.is_display_balance_stale(source) if cached is not None else False
            if cached is not None and not cached_is_stale:
                rows.append(
                    build_balance_row(
                        source_id,
                        cached,
                        source=source,
                        balance_sync_meta=balance_sync_meta,
                        cached=True,
                        stale=False,
                        status="ok",
                    )
                )
                continue

        reusable_auth_state = auth_session_provider.get_reusable_auth_state(source)
        if reusable_auth_state is not None:
            fetch_jobs.append((source_id, source, reusable_auth_state))
            continue

        if auth_session_provider.can_auto_login(source):
            fetch_jobs.append((source_id, source, source.credential.auth_state_json or {}))
            continue

        stale = source_balance_service.get_stale_cached_balance(source_id, source)
        if stale is not None:
            rows.append(
                build_balance_row(
                    source_id,
                    stale,
                    source=source,
                    balance_sync_meta=balance_sync_meta,
                    cached=True,
                    stale=True,
                    status="stale",
                    message="暂无可用登录态，已回退到旧缓存",
                )
            )
            continue

        auth_state = source.credential.auth_state_json or {}
        if auth_state:
            rows.append(
                build_cached_source_balance_row(
                    source,
                    balance_sync_meta=balance_sync_meta,
                    status="needs_refresh",
                    message="当前登录态不可用，请重新填写或刷新认证参数",
                )
            )
        else:
            rows.append(
                build_cached_source_balance_row(
                    source,
                    balance_sync_meta=balance_sync_meta,
                    status="needs_login",
                    message="请先测试登录或填写手动认证参数",
                )
            )

    if fetch_jobs:
        async with httpx.AsyncClient(timeout=source_balance_service.request_timeout) as client:
            for source_id, source, auth_state in fetch_jobs:
                balance_sync_meta = balance_sync_meta_map.get(source_id)
                try:
                    if payload.force_refresh:
                        result = await source_balance_service.force_refresh_balance_with_auth_state(
                            db,
                            source,
                            auth_state,
                            client=client,
                        )
                    else:
                        result = await source_balance_service.fetch_balance_with_auth_state(
                            db,
                            source,
                            auth_state,
                            client=client,
                            allow_cached=True,
                        )
                except Exception as exc:  # noqa: BLE001
                    rows.append(
                        _build_error_fallback_row(
                            db,
                            source_id,
                            source,
                            exc,
                            balance_sync_meta=balance_sync_meta,
                        )
                    )
                    continue

                rows.append(
                    _persist_successful_balance(
                        db,
                        source,
                        result,
                        balance_sync_meta=balance_sync_meta,
                    )
                )

    rows.sort(key=lambda item: source_ids.index(item.data_source_id) if item.data_source_id in source_ids else 9999)
    return rows


@router.post("/{source_id}/balance", response_model=DataSourceBalanceOut)
async def refresh_source_balance(source_id: int, db: Session = Depends(get_db)) -> DataSourceBalanceOut:
    source = get_source_or_404(db, source_id)
    try:
        payload = await sync_source_balance_once(db, source)
    except Exception as exc:  # noqa: BLE001
        latest_meta = data_source_service.latest_balance_sync_meta_by_source(db, [source_id]).get(source_id)
        return _build_error_fallback_row(db, source_id, source, exc, balance_sync_meta=latest_meta)
    db.refresh(source)
    latest_meta = data_source_service.latest_balance_sync_meta_by_source(db, [source_id]).get(source_id)
    result = SourceBalanceResult(
        amount=float(payload.get("amount")) if payload.get("amount") is not None else None,
        unit=str(payload.get("unit") or "balance"),
        raw_value=float(payload.get("raw_value")) if payload.get("raw_value") is not None else None,
        raw_field=None,
    )
    return build_balance_row(
        source_id,
        result,
        source=source,
        balance_sync_meta=latest_meta,
        cached=False,
        stale=False,
        status="ok",
    )


@router.get("/{source_id}/sync-logs", response_model=list[SyncLogOut])
def get_source_sync_logs(source_id: int, db: Session = Depends(get_db)) -> list[SyncLog]:
    get_source_or_404(db, source_id)
    stmt = (
        select(SyncLog)
        .where(SyncLog.data_source_id == source_id)
        .order_by(desc(SyncLog.started_at))
        .limit(200)
    )
    return list(db.scalars(stmt))
