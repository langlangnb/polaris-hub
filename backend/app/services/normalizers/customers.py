from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerBalanceSnapshot
from app.models.data_source import DataSource
from app.utils.time import parse_datetime


class CustomerNormalizer:
    def _text_or_none(self, value: object) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    def _resolve_username(self, item: dict, current_username: str | None = None) -> str | None:
        for key in (
            "username",
            "name",
            "display_name",
            "nickname",
            "remark",
            "notes",
            "user_name",
            "account_name",
        ):
            value = self._text_or_none(item.get(key))
            if value is not None:
                return value
        return self._text_or_none(current_username)

    def upsert_customers(self, db: Session, data_source: DataSource, items: list[dict]) -> None:
        existing = {
            customer.external_user_id: customer
            for customer in db.scalars(
                select(Customer).where(Customer.data_source_id == data_source.id)
            )
        }
        captured_at = datetime.now(timezone.utc)
        for item in items:
            external_user_id = int(item["id"])
            customer = existing.get(external_user_id)
            if customer is None:
                customer = Customer(
                    data_source_id=data_source.id,
                    external_user_id=external_user_id,
                    email=item.get("email", ""),
                    username=self._resolve_username(item),
                    role=item.get("role", "user"),
                    status=item.get("status", "active"),
                    balance=float(item.get("balance", 0)),
                    total_recharged=float(item.get("total_recharged", 0)),
                    concurrency_limit=int(item.get("concurrency", 0) or 0),
                    current_concurrency=int(item.get("current_concurrency", 0) or 0),
                    allowed_groups_json=item.get("allowed_groups"),
                    last_active_at=parse_datetime(item.get("last_active_at")),
                    last_used_at=parse_datetime(item.get("last_used_at")),
                    raw_payload_json=item,
                )
                db.add(customer)
                db.flush()
            else:
                customer.email = item.get("email", customer.email)
                customer.username = self._resolve_username(item, customer.username)
                customer.role = item.get("role", customer.role)
                customer.status = item.get("status", customer.status)
                customer.balance = float(item.get("balance", 0))
                customer.total_recharged = float(item.get("total_recharged", 0))
                customer.concurrency_limit = int(item.get("concurrency", 0) or 0)
                customer.current_concurrency = int(item.get("current_concurrency", 0) or 0)
                customer.allowed_groups_json = item.get("allowed_groups")
                customer.last_active_at = parse_datetime(item.get("last_active_at"))
                customer.last_used_at = parse_datetime(item.get("last_used_at"))
                customer.raw_payload_json = item
            db.add(
                CustomerBalanceSnapshot(
                    customer_id=customer.id,
                    balance=float(item.get("balance", 0)),
                    total_recharged=float(item.get("total_recharged", 0)),
                    captured_at=captured_at,
                )
            )


customer_normalizer = CustomerNormalizer()
