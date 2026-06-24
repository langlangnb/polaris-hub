from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerTagAssignment, CustomerUsageSnapshot
from app.models.tag_rule import TagRule
from app.utils.time import ensure_utc_datetime


class TagRuleEngine:
    def evaluate(self, db: Session) -> int:
        rules = list(
            db.scalars(select(TagRule).where(TagRule.is_enabled.is_(True)).order_by(TagRule.priority.desc()))
        )
        customers = list(db.scalars(select(Customer)))
        manual_assignments = list(
            db.scalars(
                select(CustomerTagAssignment).where(
                    CustomerTagAssignment.assign_source == "manual",
                    CustomerTagAssignment.released_at.is_(None),
                )
            )
        )
        manual_pairs = {(item.customer_id, item.tag_definition_id) for item in manual_assignments}
        db.execute(delete(CustomerTagAssignment).where(CustomerTagAssignment.assign_source == "auto"))
        db.flush()
        now = datetime.now(timezone.utc)
        created = 0
        for customer in customers:
            context = self._build_context(db, customer)
            for rule in rules:
                if self._matches(rule.logic_json, context):
                    if (customer.id, rule.tag_definition_id) in manual_pairs:
                        continue
                    db.add(
                        CustomerTagAssignment(
                            customer_id=customer.id,
                            tag_definition_id=rule.tag_definition_id,
                            assign_source="auto",
                            evidence_json={"context": context, "rule": rule.logic_json},
                            assigned_at=now,
                        )
                    )
                    created += 1
        db.commit()
        return created

    def _build_context(self, db: Session, customer: Customer) -> dict:
        now = datetime.now(timezone.utc)
        rows = list(
            db.scalars(
                select(CustomerUsageSnapshot)
                .where(CustomerUsageSnapshot.customer_id == customer.id)
                .order_by(CustomerUsageSnapshot.captured_at.desc())
                .limit(10)
            )
        )
        last_used_at = ensure_utc_datetime(customer.last_used_at)
        return {
            "balance": float(customer.balance),
            "total_recharged": float(customer.total_recharged),
            "today_actual_cost": float(rows[0].today_actual_cost) if rows else 0,
            "total_actual_cost": float(rows[0].total_actual_cost) if rows else 0,
            "avg_daily_cost_1d": self._avg_cost_since(rows, now - timedelta(days=1)),
            "avg_daily_cost_3d": self._avg_cost_since(rows, now - timedelta(days=3)),
            "avg_daily_cost_7d": self._avg_cost_since(rows, now - timedelta(days=7)),
            "last_used_at": last_used_at.isoformat() if last_used_at else None,
            "allowed_groups": customer.allowed_groups_json or [],
        }

    def _avg_cost_since(self, rows: list[CustomerUsageSnapshot], since: datetime) -> float:
        since_utc = ensure_utc_datetime(since)
        recent: list[float] = []
        for row in rows:
            captured_at = ensure_utc_datetime(row.captured_at)
            if captured_at is not None and since_utc is not None and captured_at >= since_utc:
                recent.append(float(row.today_actual_cost))
        if not recent:
            return 0
        return sum(recent) / len(recent)

    def _matches(self, logic_json: dict, context: dict) -> bool:
        logic = logic_json.get("logic", "and")
        conditions = logic_json.get("conditions", [])
        results = [self._match_condition(condition, context) for condition in conditions]
        return all(results) if logic == "and" else any(results)

    def _match_condition(self, condition: dict, context: dict) -> bool:
        current = context.get(condition.get("field"))
        op = condition.get("op")
        value = condition.get("value")
        if op == ">=":
            return current is not None and current >= value
        if op == "<=":
            return current is not None and current <= value
        if op == ">":
            return current is not None and current > value
        if op == "<":
            return current is not None and current < value
        if op == "==":
            return current == value
        if op == "in":
            return value in (current or [])
        return False


tag_rule_engine = TagRuleEngine()
