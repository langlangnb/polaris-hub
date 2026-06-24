from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Iterable, Sequence

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.models.alert import AlertEvent, AlertRule
from app.models.customer import Customer, CustomerUsageSnapshot
from app.models.data_source import DataSource
from app.models.group_rate import GroupRateSnapshot
from app.models.sync_log import SyncLog
from app.services.notifications.webhook import webhook_notification_provider


@dataclass(slots=True)
class PendingAlert:
    entity_type: str
    entity_key: str
    dedupe_key: str
    title: str
    message: str
    payload: dict


@dataclass(slots=True)
class CustomerAlertContext:
    customer_id: int
    email: str
    balance: float
    total_recharged: float


@dataclass(slots=True)
class GroupRateChangeCandidate:
    data_source_id: int
    data_source_name: str | None
    group_name: str
    previous_rate: float
    latest_rate: float

    @property
    def entity_key(self) -> str:
        return f"{self.data_source_id}:{self.group_name}"


@dataclass(slots=True)
class SyncFailureCandidate:
    data_source_id: int | None
    data_source_name: str | None
    sync_type: str
    error_message: str | None
    started_at: datetime

    @property
    def entity_key(self) -> str:
        return f"{self.data_source_id or 0}:{self.sync_type}"


class AlertRuleEngine:
    async def evaluate(self, db: Session) -> int:
        rules = list(db.scalars(select(AlertRule).where(AlertRule.is_enabled.is_(True))))
        if not rules:
            return 0

        now = datetime.now(timezone.utc)
        events: list[AlertEvent] = []
        webhook_payloads: list[dict] = []

        customer_rules = [
            rule for rule in rules if rule.trigger_type in {"zero_balance", "fixed_threshold", "predicted_depletion"}
        ]
        if customer_rules:
            customer_events, customer_webhooks = self._evaluate_customer_rules(db, customer_rules, now)
            events.extend(customer_events)
            webhook_payloads.extend(customer_webhooks)

        rate_change_rules = [rule for rule in rules if rule.trigger_type == "rate_change"]
        if rate_change_rules:
            rate_events, rate_webhooks = self._evaluate_rate_change_rules(db, rate_change_rules, now)
            events.extend(rate_events)
            webhook_payloads.extend(rate_webhooks)

        sync_failure_rules = [rule for rule in rules if rule.trigger_type == "sync_failure"]
        if sync_failure_rules:
            sync_events, sync_webhooks = self._evaluate_sync_failure_rules(db, sync_failure_rules, now)
            events.extend(sync_events)
            webhook_payloads.extend(sync_webhooks)

        upstream_low_balance_rules = [rule for rule in rules if rule.trigger_type == "upstream_low_balance"]
        if upstream_low_balance_rules:
            upstream_events, upstream_webhooks = self._evaluate_upstream_low_balance_rules(
                db, upstream_low_balance_rules, now
            )
            events.extend(upstream_events)
            webhook_payloads.extend(upstream_webhooks)

        if events:
            db.add_all(events)
        db.commit()

        await self._dispatch_webhooks(webhook_payloads)
        return len(events)

    def _evaluate_customer_rules(
        self,
        db: Session,
        rules: Sequence[AlertRule],
        now: datetime,
    ) -> tuple[list[AlertEvent], list[dict]]:
        customer_rows = self._load_customer_contexts(db)
        if not customer_rows:
            return [], []

        needed_days = {
            int((rule.config_json or {}).get("days", 3) or 3)
            for rule in rules
            if rule.trigger_type == "predicted_depletion"
        }
        avg_cost_maps = {
            days: self._load_recent_avg_costs(db, days, now)
            for days in needed_days
        }

        events: list[AlertEvent] = []
        webhook_payloads: list[dict] = []
        for rule in rules:
            pending: list[PendingAlert] = []
            trigger_type = rule.trigger_type

            if trigger_type == "zero_balance":
                pending = [
                    self._build_customer_pending_alert(
                        rule=rule,
                        customer=row,
                        now=now,
                        payload={
                            "balance": row.balance,
                            "total_recharged": row.total_recharged,
                        },
                        message=f"{row.email} 当前余额为 0，请尽快处理。",
                    )
                    for row in customer_rows
                    if row.balance <= 0
                ]
            elif trigger_type == "fixed_threshold":
                threshold = float((rule.config_json or {}).get("threshold", 0) or 0)
                pending = [
                    self._build_customer_pending_alert(
                        rule=rule,
                        customer=row,
                        now=now,
                        payload={
                            "balance": row.balance,
                            "total_recharged": row.total_recharged,
                            "threshold": threshold,
                        },
                        message=f"{row.email} 当前余额 {self._format_number(row.balance)}，低于阈值 {self._format_number(threshold)}。",
                    )
                    for row in customer_rows
                    if row.balance < threshold
                ]
            elif trigger_type == "predicted_depletion":
                days = int((rule.config_json or {}).get("days", 3) or 3)
                remain_days_threshold = float((rule.config_json or {}).get("remain_days_threshold", 1) or 1)
                avg_cost_map = avg_cost_maps.get(days, {})
                for row in customer_rows:
                    avg_daily_cost = avg_cost_map.get(row.customer_id, 0.0)
                    if avg_daily_cost <= 0:
                        continue
                    remain_days = row.balance / avg_daily_cost
                    if remain_days > remain_days_threshold:
                        continue
                    pending.append(
                        self._build_customer_pending_alert(
                            rule=rule,
                            customer=row,
                            now=now,
                            payload={
                                "balance": row.balance,
                                "total_recharged": row.total_recharged,
                                "avg_daily_cost": avg_daily_cost,
                                "remain_days": remain_days,
                                "remain_days_threshold": remain_days_threshold,
                                "days": days,
                            },
                            message=(
                                f"{row.email} 按近 {days} 天平均消耗 {self._format_number(avg_daily_cost)} 预测，"
                                f"预计剩余 {self._format_number(remain_days)} 天。"
                            ),
                        )
                    )

            cooled_keys = self._load_cooldown_entity_keys(
                db=db,
                rule=rule,
                entity_type="customer",
                entity_keys=[item.entity_key for item in pending],
                now=now,
            )
            filtered = [item for item in pending if item.entity_key not in cooled_keys]
            events.extend(self._build_alert_events(rule, filtered, now))
            webhook_payloads.extend(self._build_webhook_payloads(rule, filtered, now))

        return events, webhook_payloads

    def _evaluate_rate_change_rules(
        self,
        db: Session,
        rules: Sequence[AlertRule],
        now: datetime,
    ) -> tuple[list[AlertEvent], list[dict]]:
        candidates = self._load_group_rate_change_candidates(db)
        if not candidates:
            return [], []

        events: list[AlertEvent] = []
        webhook_payloads: list[dict] = []
        candidate_keys = [candidate.entity_key for candidate in candidates]
        for rule in rules:
            cooled_keys = self._load_cooldown_entity_keys(
                db=db,
                rule=rule,
                entity_type="group_rate",
                entity_keys=candidate_keys,
                now=now,
            )
            pending = [
                PendingAlert(
                    entity_type="group_rate",
                    entity_key=candidate.entity_key,
                    dedupe_key=f"group_rate:{candidate.entity_key}",
                    title=(
                        f"倍率变动 - {candidate.data_source_name} / {candidate.group_name}"
                        if candidate.data_source_name
                        else f"倍率变动 - {candidate.group_name}"
                    ),
                    message=(
                        f"{candidate.data_source_name or '数据源'} 的 {candidate.group_name} 倍率"
                        f"从 {self._format_number(candidate.previous_rate)} 变为 {self._format_number(candidate.latest_rate)}。"
                    ),
                    payload={
                        "data_source_id": candidate.data_source_id,
                        "data_source_name": candidate.data_source_name,
                        "group_name": candidate.group_name,
                        "previous": candidate.previous_rate,
                        "latest": candidate.latest_rate,
                    },
                )
                for candidate in candidates
                if candidate.entity_key not in cooled_keys
            ]
            events.extend(self._build_alert_events(rule, pending, now))
            webhook_payloads.extend(self._build_webhook_payloads(rule, pending, now))

        return events, webhook_payloads

    def _evaluate_sync_failure_rules(
        self,
        db: Session,
        rules: Sequence[AlertRule],
        now: datetime,
    ) -> tuple[list[AlertEvent], list[dict]]:
        candidates = self._load_sync_failure_candidates(db)
        if not candidates:
            return [], []

        candidate_keys = [candidate.entity_key for candidate in candidates]
        events: list[AlertEvent] = []
        webhook_payloads: list[dict] = []
        for rule in rules:
            cooled_keys = self._load_cooldown_entity_keys(
                db=db,
                rule=rule,
                entity_type="data_source",
                entity_keys=candidate_keys,
                now=now,
            )
            pending = [
                PendingAlert(
                    entity_type="data_source",
                    entity_key=candidate.entity_key,
                    dedupe_key=f"sync_failure:{candidate.entity_key}",
                    title=(
                        f"同步失败 - {candidate.data_source_name} / {candidate.sync_type}"
                        if candidate.data_source_name
                        else f"同步失败 - {candidate.sync_type}"
                    ),
                    message=(
                        candidate.error_message
                        or f"{candidate.sync_type} 最近一次同步失败，请检查数据源状态。"
                    ),
                    payload={
                        "data_source_id": candidate.data_source_id,
                        "data_source_name": candidate.data_source_name,
                        "sync_type": candidate.sync_type,
                        "started_at": candidate.started_at.isoformat(),
                    },
                )
                for candidate in candidates
                if candidate.entity_key not in cooled_keys
            ]
            events.extend(self._build_alert_events(rule, pending, now))
            webhook_payloads.extend(self._build_webhook_payloads(rule, pending, now))

        return events, webhook_payloads

    def _evaluate_upstream_low_balance_rules(
        self,
        db: Session,
        rules: Sequence[AlertRule],
        now: datetime,
    ) -> tuple[list[AlertEvent], list[dict]]:
        sources = list(
            db.scalars(
                select(DataSource).where(
                    DataSource.is_enabled.is_(True),
                    DataSource.source_kind == "upstream_rate",
                )
            )
        )
        if not sources:
            return [], []

        events: list[AlertEvent] = []
        webhook_payloads: list[dict] = []
        for rule in rules:
            threshold = float((rule.config_json or {}).get("threshold", 0) or 0)
            pending: list[PendingAlert] = []
            for source in sources:
                current_balance = self._numeric_value(source.cached_balance_amount)
                raw_balance = self._numeric_value(source.cached_balance_raw)
                balance_value = current_balance if current_balance is not None else raw_balance
                if balance_value is None or balance_value >= threshold:
                    continue
                pending.append(
                    PendingAlert(
                        entity_type="data_source",
                        entity_key=str(source.id),
                        dedupe_key=f"upstream_low_balance:{source.id}",
                        title=f"上游余额不足 - {source.name}",
                        message=(
                            f"{source.name} 当前余额 {self._format_number(balance_value)} "
                            f"{source.cached_balance_unit or 'balance'}，低于阈值 {self._format_number(threshold)}。"
                        ),
                        payload={
                            "data_source_id": source.id,
                            "data_source_name": source.name,
                            "platform": source.platform,
                            "balance": current_balance,
                            "balance_raw": raw_balance,
                            "balance_unit": source.cached_balance_unit or "balance",
                            "threshold": threshold,
                            "balance_updated_at": source.cached_balance_updated_at.isoformat()
                            if source.cached_balance_updated_at
                            else None,
                        },
                    )
                )

            cooled_keys = self._load_cooldown_entity_keys(
                db=db,
                rule=rule,
                entity_type="data_source",
                entity_keys=[item.entity_key for item in pending],
                now=now,
            )
            filtered = [item for item in pending if item.entity_key not in cooled_keys]
            events.extend(self._build_alert_events(rule, filtered, now))
            webhook_payloads.extend(self._build_webhook_payloads(rule, filtered, now))

        return events, webhook_payloads

    def _load_customer_contexts(self, db: Session) -> list[CustomerAlertContext]:
        rows = db.execute(
            select(
                Customer.id,
                Customer.email,
                Customer.balance,
                Customer.total_recharged,
            )
        ).all()
        return [
            CustomerAlertContext(
                customer_id=customer_id,
                email=email,
                balance=self._numeric_value(balance) or 0.0,
                total_recharged=self._numeric_value(total_recharged) or 0.0,
            )
            for customer_id, email, balance, total_recharged in rows
        ]

    def _load_recent_avg_costs(self, db: Session, days: int, now: datetime) -> dict[int, float]:
        since = now - timedelta(days=days)
        rows = db.execute(
            select(
                CustomerUsageSnapshot.customer_id,
                func.avg(CustomerUsageSnapshot.today_actual_cost),
            )
            .where(CustomerUsageSnapshot.captured_at >= since)
            .group_by(CustomerUsageSnapshot.customer_id)
        ).all()
        return {
            customer_id: float(avg_cost or 0)
            for customer_id, avg_cost in rows
        }

    def _load_group_rate_change_candidates(self, db: Session) -> list[GroupRateChangeCandidate]:
        rows = db.execute(
            select(
                GroupRateSnapshot.data_source_id,
                DataSource.name,
                GroupRateSnapshot.group_name,
                GroupRateSnapshot.rate_multiplier,
                GroupRateSnapshot.captured_at,
            )
            .join(DataSource, DataSource.id == GroupRateSnapshot.data_source_id)
            .order_by(
                GroupRateSnapshot.data_source_id.asc(),
                GroupRateSnapshot.group_name.asc(),
                desc(GroupRateSnapshot.captured_at),
            )
        ).all()

        grouped_rows: dict[tuple[int, str], list[tuple[int, str | None, str, Decimal | float, datetime]]] = {}
        for row in rows:
            key = (row[0], row[2])
            bucket = grouped_rows.setdefault(key, [])
            if len(bucket) < 2:
                bucket.append(row)

        candidates: list[GroupRateChangeCandidate] = []
        for (data_source_id, group_name), bucket in grouped_rows.items():
            if len(bucket) < 2:
                continue
            latest_rate = float(bucket[0][3] or 0)
            previous_rate = float(bucket[1][3] or 0)
            if latest_rate == previous_rate:
                continue
            candidates.append(
                GroupRateChangeCandidate(
                    data_source_id=data_source_id,
                    data_source_name=bucket[0][1],
                    group_name=group_name,
                    previous_rate=previous_rate,
                    latest_rate=latest_rate,
                )
            )
        return candidates

    def _load_sync_failure_candidates(self, db: Session) -> list[SyncFailureCandidate]:
        source_name_map = {
            source_id: name
            for source_id, name in db.execute(select(DataSource.id, DataSource.name)).all()
        }
        rows = list(
            db.scalars(
                select(SyncLog)
                .where(SyncLog.status == "failed")
                .order_by(desc(SyncLog.started_at))
                .limit(200)
            )
        )
        latest_by_key: dict[str, SyncFailureCandidate] = {}
        for row in rows:
            candidate = SyncFailureCandidate(
                data_source_id=row.data_source_id,
                data_source_name=source_name_map.get(row.data_source_id) if row.data_source_id else None,
                sync_type=row.sync_type,
                error_message=row.error_message,
                started_at=row.started_at,
            )
            latest_by_key.setdefault(candidate.entity_key, candidate)
        return list(latest_by_key.values())

    def _load_cooldown_entity_keys(
        self,
        db: Session,
        rule: AlertRule,
        entity_type: str,
        entity_keys: Sequence[str],
        now: datetime,
    ) -> set[str]:
        if not entity_keys:
            return set()

        since = now - timedelta(minutes=rule.cooldown_minutes)
        rows = db.execute(
            select(AlertEvent.entity_key)
            .where(
                AlertEvent.alert_rule_id == rule.id,
                AlertEvent.entity_type == entity_type,
                AlertEvent.entity_key.in_(list(dict.fromkeys(entity_keys))),
                AlertEvent.triggered_at >= since,
            )
            .group_by(AlertEvent.entity_key)
        ).all()
        return {entity_key for (entity_key,) in rows}

    def _build_customer_pending_alert(
        self,
        rule: AlertRule,
        customer: CustomerAlertContext,
        now: datetime,
        payload: dict,
        message: str,
    ) -> PendingAlert:
        return PendingAlert(
            entity_type="customer",
            entity_key=str(customer.customer_id),
            dedupe_key=f"customer:{customer.customer_id}:{rule.trigger_type}",
            title=f"客户提醒 - {customer.email}",
            message=message,
            payload=payload,
        )

    def _build_alert_events(
        self,
        rule: AlertRule,
        pending_alerts: Iterable[PendingAlert],
        now: datetime,
    ) -> list[AlertEvent]:
        return [
            AlertEvent(
                alert_rule_id=rule.id,
                entity_type=item.entity_type,
                entity_key=item.entity_key,
                dedupe_key=item.dedupe_key,
                severity=rule.severity,
                title=item.title,
                message=item.message,
                payload_json=item.payload,
                status="new",
                triggered_at=now,
            )
            for item in pending_alerts
        ]

    def _build_webhook_payloads(
        self,
        rule: AlertRule,
        pending_alerts: Iterable[PendingAlert],
        now: datetime,
    ) -> list[dict]:
        channel = rule.channel_json or {}
        if channel.get("type") != "webhook":
            return []

        return [
            {
                "rule_name": rule.name,
                "severity": rule.severity,
                "entity_type": item.entity_type,
                "entity_key": item.entity_key,
                "title": item.title,
                "message": item.message,
                "payload": item.payload,
                "triggered_at": now.isoformat(),
                "webhook_url": channel.get("webhook_url"),
            }
            for item in pending_alerts
        ]

    async def _dispatch_webhooks(self, payloads: Sequence[dict]) -> None:
        for payload in payloads:
            try:
                await webhook_notification_provider.send(payload)
            except Exception:
                continue

    def _numeric_value(self, value: Decimal | float | int | None) -> float | None:
        if value is None:
            return None
        return float(value)

    def _format_number(self, value: float) -> str:
        text = f"{value:.6f}".rstrip("0").rstrip(".")
        return text or "0"


alert_rule_engine = AlertRuleEngine()
