from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import AdminUser
from app.core.database import get_db
from app.models.alert import AlertEvent, AlertRule
from app.schemas.alert import AlertEventOut, AlertRuleCreate, AlertRuleOut, AlertRuleUpdate, AlertSummaryOut
from app.schemas.common import MessageResponse


alert_rule_router = APIRouter(dependencies=[AdminUser])
alert_router = APIRouter(dependencies=[AdminUser])


@alert_rule_router.get("", response_model=list[AlertRuleOut])
def list_alert_rules(db: Session = Depends(get_db)) -> list[AlertRule]:
    return list(db.scalars(select(AlertRule).order_by(AlertRule.id.desc())))


@alert_rule_router.post("", response_model=AlertRuleOut, status_code=status.HTTP_201_CREATED)
def create_alert_rule(payload: AlertRuleCreate, db: Session = Depends(get_db)) -> AlertRule:
    alert_rule = AlertRule(**payload.model_dump())
    db.add(alert_rule)
    db.commit()
    db.refresh(alert_rule)
    return alert_rule


@alert_rule_router.put("/{rule_id}", response_model=AlertRuleOut)
def update_alert_rule(rule_id: int, payload: AlertRuleUpdate, db: Session = Depends(get_db)) -> AlertRule:
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="提醒规则不存在")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(rule, key, value)
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@alert_rule_router.delete("/{rule_id}", response_model=MessageResponse)
def delete_alert_rule(rule_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    rule = db.get(AlertRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="提醒规则不存在")
    db.delete(rule)
    db.commit()
    return MessageResponse(message="提醒规则已删除")


@alert_router.get("", response_model=list[AlertEventOut])
def list_alerts(
    db: Session = Depends(get_db),
    keyword: str | None = None,
    status_value: str | None = Query(default=None, alias="status"),
    severity: str | None = None,
    entity_type: str | None = None,
    trigger_type: str | None = None,
    trigger_types: str | None = None,
    rule_id: int | None = None,
    unresolved_only: bool = False,
    limit: int = Query(default=500, ge=1, le=2000),
) -> list[AlertEventOut]:
    stmt = select(
        AlertEvent,
        AlertRule.name.label("rule_name"),
        AlertRule.trigger_type.label("trigger_type"),
    ).join(AlertRule, AlertRule.id == AlertEvent.alert_rule_id)
    if keyword:
        stmt = stmt.where(
            or_(
                AlertEvent.title.ilike(f"%{keyword}%"),
                AlertEvent.message.ilike(f"%{keyword}%"),
                AlertEvent.entity_key.ilike(f"%{keyword}%"),
                AlertRule.name.ilike(f"%{keyword}%"),
            )
        )
    if status_value:
        stmt = stmt.where(AlertEvent.status == status_value)
    if severity:
        stmt = stmt.where(AlertEvent.severity == severity)
    if entity_type:
        stmt = stmt.where(AlertEvent.entity_type == entity_type)
    if trigger_type:
        stmt = stmt.where(AlertRule.trigger_type == trigger_type)
    if trigger_types:
        values = [item.strip() for item in trigger_types.split(",") if item.strip()]
        if values:
            stmt = stmt.where(AlertRule.trigger_type.in_(values))
    if rule_id is not None:
        stmt = stmt.where(AlertEvent.alert_rule_id == rule_id)
    if unresolved_only:
        stmt = stmt.where(AlertEvent.status != "resolved")
    rows = db.execute(stmt.order_by(desc(AlertEvent.triggered_at)).limit(limit)).all()
    return [
        AlertEventOut.model_validate(
            {
                **alert.__dict__,
                "rule_name": rule_name,
                "trigger_type": trigger_type,
            }
        )
        for alert, rule_name, trigger_type in rows
    ]


@alert_router.get("/summary", response_model=AlertSummaryOut)
def get_alert_summary(db: Session = Depends(get_db)) -> AlertSummaryOut:
    start_of_today = datetime.now(ZoneInfo("Asia/Shanghai")).replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    ).astimezone(timezone.utc)
    stmt = select(
        func.count(AlertEvent.id).label("total"),
        func.sum(case((AlertEvent.status != "resolved", 1), else_=0)).label("unresolved"),
        func.sum(case((AlertEvent.severity.in_(("critical", "high")), 1), else_=0)).label("critical"),
        func.sum(
            case(
                (
                    (AlertEvent.status != "resolved")
                    & AlertEvent.severity.in_(("critical", "high")),
                    1,
                ),
                else_=0,
            )
        ).label("unresolved_critical"),
        func.sum(case((AlertEvent.entity_type == "data_source", 1), else_=0)).label("data_source"),
        func.sum(
            case(
                (AlertEvent.dedupe_key.like("upstream_low_balance:%"), 1),
                else_=0,
            )
        ).label("upstream_low_balance"),
        func.sum(
            case(
                (
                    AlertRule.trigger_type.in_(("sync_failure", "balance_fetch_failure")),
                    1,
                ),
                else_=0,
            )
        ).label("sync_failure"),
        func.sum(case((AlertRule.trigger_type == "rate_change", 1), else_=0)).label("rate_change"),
        func.sum(
            case(
                (
                    AlertEvent.entity_type == "customer",
                    1,
                ),
                else_=0,
            )
        ).label("customer_balance"),
        func.sum(case((AlertEvent.entity_type == "pool_account", 1), else_=0)).label("pool_account"),
        func.sum(case((AlertEvent.triggered_at >= start_of_today, 1), else_=0)).label("new_today"),
    ).join(AlertRule, AlertRule.id == AlertEvent.alert_rule_id)
    row = db.execute(stmt).one()
    return AlertSummaryOut(
        total=int(row.total or 0),
        unresolved=int(row.unresolved or 0),
        critical=int(row.critical or 0),
        unresolved_critical=int(row.unresolved_critical or 0),
        data_source=int(row.data_source or 0),
        upstream_low_balance=int(row.upstream_low_balance or 0),
        sync_failure=int(row.sync_failure or 0),
        rate_change=int(row.rate_change or 0),
        customer_balance=int(row.customer_balance or 0),
        pool_account=int(row.pool_account or 0),
        new_today=int(row.new_today or 0),
    )


@alert_router.post("/{alert_id}/resolve", response_model=MessageResponse)
def resolve_alert(alert_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    alert = db.get(AlertEvent, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="告警不存在")
    alert.status = "resolved"
    alert.resolved_at = datetime.now(timezone.utc)
    db.add(alert)
    db.commit()
    return MessageResponse(message="告警已处理")


@alert_router.post("/{alert_id}/resend", response_model=MessageResponse)
def resend_alert(alert_id: int, db: Session = Depends(get_db)) -> MessageResponse:
    alert = db.get(AlertEvent, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="告警不存在")
    alert.status = "new"
    db.add(alert)
    db.commit()
    return MessageResponse(message="告警已重新入列")
