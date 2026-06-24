from datetime import datetime, timedelta, timezone
from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Float, String, and_, case, cast, desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AdminUser
from app.core.database import get_db
from app.jobs.customer_sync import sync_own_customers
from app.models.customer import (
    Customer,
    CustomerBalanceHistory,
    CustomerBalanceSnapshot,
    CustomerTagAssignment,
    CustomerUsageSnapshot,
)
from app.models.data_source import DataSource
from app.schemas.common import MessageResponse
from app.schemas.customer import (
    CustomerBalanceHistoryOut,
    CustomerBalanceSnapshotOut,
    CustomerListOut,
    CustomerListSummary,
    CustomerOut,
    CustomerUsageSnapshotOut,
    ManualTagRequest,
)


router = APIRouter(dependencies=[AdminUser])


@router.post("/sync-now", response_model=dict)
async def sync_customers_now(db: Session = Depends(get_db)) -> dict:
    sources = list(
        db.scalars(
            select(DataSource).where(
                DataSource.is_enabled.is_(True),
                DataSource.source_kind == "own_customer",
            )
        )
    )
    results: list[dict] = []
    success_count = 0
    failed_count = 0
    total_customers = 0
    for source in sources:
        try:
            result = await sync_own_customers(db, source)
            count = int(result.get("customers", 0) or 0)
            total_customers += count
            success_count += 1
            results.append(
                {
                    "data_source_id": source.id,
                    "data_source_name": source.name,
                    "status": "success",
                    **result,
                }
            )
        except Exception as exc:  # noqa: BLE001
            failed_count += 1
            db.rollback()
            results.append(
                {
                    "data_source_id": source.id,
                    "data_source_name": source.name,
                    "status": "failed",
                    "error": str(exc),
                }
            )
    return {
        "total_sources": len(sources),
        "success_count": success_count,
        "failed_count": failed_count,
        "total_customers": total_customers,
        "results": results,
    }


def get_customer_or_404(db: Session, customer_id: int) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
    return customer


def _build_customer_metrics(now: datetime) -> dict[str, object]:
    latest_usage_at = (
        select(
            CustomerUsageSnapshot.customer_id.label("customer_id"),
            func.max(CustomerUsageSnapshot.captured_at).label("captured_at"),
        )
        .group_by(CustomerUsageSnapshot.customer_id)
        .subquery()
    )
    latest_usage = (
        select(
            CustomerUsageSnapshot.customer_id.label("customer_id"),
            CustomerUsageSnapshot.today_actual_cost.label("today_actual_cost"),
            CustomerUsageSnapshot.total_actual_cost.label("total_actual_cost"),
            CustomerUsageSnapshot.captured_at.label("captured_at"),
        )
        .join(
            latest_usage_at,
            and_(
                CustomerUsageSnapshot.customer_id == latest_usage_at.c.customer_id,
                CustomerUsageSnapshot.captured_at == latest_usage_at.c.captured_at,
            ),
        )
        .subquery()
    )
    usage_avg_3d = (
        select(
            CustomerUsageSnapshot.customer_id.label("customer_id"),
            func.avg(CustomerUsageSnapshot.today_actual_cost).label("avg_daily_cost_3d"),
        )
        .where(CustomerUsageSnapshot.captured_at >= now - timedelta(days=3))
        .group_by(CustomerUsageSnapshot.customer_id)
        .subquery()
    )

    balance_value = cast(Customer.balance, Float)
    today_actual_cost = cast(latest_usage.c.today_actual_cost, Float)
    total_actual_cost = cast(latest_usage.c.total_actual_cost, Float)
    avg_daily_cost_3d = cast(usage_avg_3d.c.avg_daily_cost_3d, Float)
    predicted_remain_days = case(
        (avg_daily_cost_3d > 0, balance_value / avg_daily_cost_3d),
        else_=None,
    )
    balance_health = case(
        (balance_value <= 0, "empty"),
        (and_(avg_daily_cost_3d > 0, predicted_remain_days <= 1), "warning"),
        (
            and_(
                avg_daily_cost_3d > 0,
                predicted_remain_days > 1,
                predicted_remain_days <= 3,
            ),
            "low",
        ),
        else_="healthy",
    )
    return {
        "latest_usage": latest_usage,
        "usage_avg_3d": usage_avg_3d,
        "today_actual_cost": today_actual_cost,
        "total_actual_cost": total_actual_cost,
        "avg_daily_cost_3d": avg_daily_cost_3d,
        "predicted_remain_days": predicted_remain_days,
        "balance_health": balance_health,
    }


def _build_customer_base_stmt(
    now: datetime,
    *,
    keyword: str | None,
    status_value: str | None,
    min_balance: float | None,
    max_balance: float | None,
    min_recharged: float | None,
    balance_health: str | None,
):
    metrics = _build_customer_metrics(now)
    stmt = (
        select(
            Customer.id.label("id"),
            Customer.data_source_id.label("data_source_id"),
            Customer.external_user_id.label("external_user_id"),
            Customer.email.label("email"),
            Customer.username.label("username"),
            Customer.role.label("role"),
            Customer.status.label("status"),
            Customer.balance.label("balance"),
            Customer.total_recharged.label("total_recharged"),
            Customer.concurrency_limit.label("concurrency_limit"),
            Customer.current_concurrency.label("current_concurrency"),
            Customer.allowed_groups_json.label("allowed_groups_json"),
            Customer.last_active_at.label("last_active_at"),
            Customer.last_used_at.label("last_used_at"),
            metrics["today_actual_cost"].label("today_actual_cost"),
            metrics["total_actual_cost"].label("total_actual_cost"),
            metrics["avg_daily_cost_3d"].label("avg_daily_cost_3d"),
            metrics["predicted_remain_days"].label("predicted_remain_days"),
            metrics["balance_health"].label("balance_health"),
            Customer.created_at.label("created_at"),
            Customer.updated_at.label("updated_at"),
        )
        .outerjoin(metrics["latest_usage"], Customer.id == metrics["latest_usage"].c.customer_id)
        .outerjoin(metrics["usage_avg_3d"], Customer.id == metrics["usage_avg_3d"].c.customer_id)
    )

    if keyword:
        stmt = stmt.where(
            or_(
                Customer.email.ilike(f"%{keyword}%"),
                Customer.username.ilike(f"%{keyword}%"),
                cast(Customer.external_user_id, String).ilike(f"%{keyword}%"),
            )
        )
    if status_value:
        stmt = stmt.where(Customer.status == status_value)
    if min_balance is not None:
        stmt = stmt.where(Customer.balance >= min_balance)
    if max_balance is not None:
        stmt = stmt.where(Customer.balance <= max_balance)
    if min_recharged is not None:
        stmt = stmt.where(Customer.total_recharged >= min_recharged)
    if balance_health:
        stmt = stmt.where(metrics["balance_health"] == balance_health)

    return stmt, metrics


def _serialize_customer_row(row) -> CustomerOut:
    return CustomerOut.model_validate(dict(row._mapping))


@router.get("", response_model=CustomerListOut)
def list_customers(
    db: Session = Depends(get_db),
    keyword: str | None = None,
    status_value: str | None = Query(default=None, alias="status"),
    min_balance: float | None = None,
    max_balance: float | None = None,
    min_recharged: float | None = None,
    balance_health: str | None = None,
    sort_by: str = "balance",
    sort_order: str = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=200),
) -> CustomerListOut:
    now = datetime.now(timezone.utc)
    base_stmt, metrics = _build_customer_base_stmt(
        now,
        keyword=keyword,
        status_value=status_value,
        min_balance=min_balance,
        max_balance=max_balance,
        min_recharged=min_recharged,
        balance_health=balance_health,
    )
    base_subquery = base_stmt.subquery()
    total = db.scalar(select(func.count()).select_from(base_subquery)) or 0

    summary_row = db.execute(
        select(
            func.coalesce(
                func.sum(case((base_subquery.c.balance_health == "healthy", 1), else_=0)),
                0,
            ).label("healthy"),
            func.coalesce(
                func.sum(case((base_subquery.c.balance_health == "low", 1), else_=0)),
                0,
            ).label("low"),
            func.coalesce(
                func.sum(case((base_subquery.c.balance_health == "warning", 1), else_=0)),
                0,
            ).label("warning"),
            func.coalesce(
                func.sum(case((base_subquery.c.balance_health == "empty", 1), else_=0)),
                0,
            ).label("empty"),
            func.coalesce(
                func.sum(case((base_subquery.c.today_actual_cost > 0, 1), else_=0)),
                0,
            ).label("active_today"),
        )
    ).one()

    sort_column = {
        "balance": Customer.balance,
        "total_recharged": Customer.total_recharged,
        "last_used_at": Customer.last_used_at,
        "today_actual_cost": metrics["today_actual_cost"],
        "total_actual_cost": metrics["total_actual_cost"],
        "avg_daily_cost_3d": metrics["avg_daily_cost_3d"],
        "predicted_remain_days": metrics["predicted_remain_days"],
    }.get(sort_by, Customer.balance)
    null_rank = case((sort_column.is_(None), 1), else_=0)
    ordered_stmt = base_stmt.order_by(
        null_rank.asc(),
        sort_column.asc() if sort_order == "asc" else sort_column.desc(),
        Customer.id.asc(),
    )
    rows = db.execute(ordered_stmt.offset((page - 1) * page_size).limit(page_size)).all()
    total_pages = ceil(total / page_size) if total else 0

    return CustomerListOut(
        items=[_serialize_customer_row(row) for row in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        summary=CustomerListSummary.model_validate(dict(summary_row._mapping)),
    )


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(customer_id: int, db: Session = Depends(get_db)) -> CustomerOut:
    now = datetime.now(timezone.utc)
    base_stmt, _ = _build_customer_base_stmt(
        now,
        keyword=None,
        status_value=None,
        min_balance=None,
        max_balance=None,
        min_recharged=None,
        balance_health=None,
    )
    row = db.execute(base_stmt.where(Customer.id == customer_id).limit(1)).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
    return _serialize_customer_row(row)


@router.get("/{customer_id}/balance-snapshots", response_model=list[CustomerBalanceSnapshotOut])
def get_balance_snapshots(customer_id: int, db: Session = Depends(get_db)) -> list[CustomerBalanceSnapshot]:
    get_customer_or_404(db, customer_id)
    stmt = (
        select(CustomerBalanceSnapshot)
        .where(CustomerBalanceSnapshot.customer_id == customer_id)
        .order_by(desc(CustomerBalanceSnapshot.captured_at))
        .limit(200)
    )
    return list(db.scalars(stmt))


@router.get("/{customer_id}/usage-snapshots", response_model=list[CustomerUsageSnapshotOut])
def get_usage_snapshots(customer_id: int, db: Session = Depends(get_db)) -> list[CustomerUsageSnapshot]:
    get_customer_or_404(db, customer_id)
    stmt = (
        select(CustomerUsageSnapshot)
        .where(CustomerUsageSnapshot.customer_id == customer_id)
        .order_by(desc(CustomerUsageSnapshot.captured_at))
        .limit(200)
    )
    return list(db.scalars(stmt))


@router.get("/{customer_id}/balance-history", response_model=list[CustomerBalanceHistoryOut])
def get_balance_history(customer_id: int, db: Session = Depends(get_db)) -> list[CustomerBalanceHistory]:
    get_customer_or_404(db, customer_id)
    stmt = (
        select(CustomerBalanceHistory)
        .where(CustomerBalanceHistory.customer_id == customer_id)
        .order_by(desc(CustomerBalanceHistory.captured_at))
        .limit(200)
    )
    return list(db.scalars(stmt))


@router.post("/{customer_id}/manual-tags", response_model=MessageResponse)
def add_manual_tag(
    customer_id: int,
    payload: ManualTagRequest,
    db: Session = Depends(get_db),
) -> MessageResponse:
    get_customer_or_404(db, customer_id)
    existing = db.scalar(
        select(CustomerTagAssignment).where(
            CustomerTagAssignment.customer_id == customer_id,
            CustomerTagAssignment.tag_definition_id == payload.tag_definition_id,
            CustomerTagAssignment.assign_source == "manual",
            CustomerTagAssignment.released_at.is_(None),
        )
    )
    if existing is None:
        db.add(
            CustomerTagAssignment(
                customer_id=customer_id,
                tag_definition_id=payload.tag_definition_id,
                assign_source="manual",
                assigned_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
    return MessageResponse(message="Tag added")


@router.delete("/{customer_id}/manual-tags/{tag_id}", response_model=MessageResponse)
def remove_manual_tag(customer_id: int, tag_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    get_customer_or_404(db, customer_id)
    assignments = list(
        db.scalars(
            select(CustomerTagAssignment).where(
                CustomerTagAssignment.customer_id == customer_id,
                CustomerTagAssignment.tag_definition_id == tag_id,
                CustomerTagAssignment.assign_source == "manual",
                CustomerTagAssignment.released_at.is_(None),
            )
        )
    )
    now = datetime.now(timezone.utc)
    for assignment in assignments:
        assignment.released_at = now
        db.add(assignment)
    if assignments:
        db.commit()
    return MessageResponse(message="Tag removed")
