from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerBalanceHistory
from app.utils.time import parse_datetime


class BalanceHistoryNormalizer:
    def upsert_history(
        self,
        db: Session,
        customer: Customer,
        items: list[dict],
        captured_at: datetime,
    ) -> None:
        existing_ids = {
            value
            for value in db.scalars(
                select(CustomerBalanceHistory.external_record_id).where(
                    CustomerBalanceHistory.customer_id == customer.id
                )
            )
        }
        for item in items:
            external_record_id = int(item["id"])
            if external_record_id in existing_ids:
                continue
            db.add(
                CustomerBalanceHistory(
                    customer_id=customer.id,
                    external_record_id=external_record_id,
                    code=item.get("code"),
                    type=item.get("type", "balance"),
                    value=float(item.get("value", 0)),
                    status=item.get("status", "unknown"),
                    used_by=item.get("used_by"),
                    used_at=parse_datetime(item.get("used_at")),
                    created_at_remote=parse_datetime(item.get("created_at")),
                    notes=item.get("notes"),
                    raw_payload_json=item,
                    captured_at=captured_at,
                )
            )


balance_history_normalizer = BalanceHistoryNormalizer()
