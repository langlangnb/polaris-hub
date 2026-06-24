from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.data_source import DataSource
from app.services.auth_session import auth_session_provider
from app.services.collectors.base import BaseCollector, CollectResult
from app.services.normalizers.balance_history import balance_history_normalizer
from app.services.normalizers.customers import customer_normalizer
from app.services.normalizers.usage import usage_normalizer


class OwnSub2ApiAdminCollector(BaseCollector):
    async def sync_all(self, db: Session, data_source: DataSource) -> dict:
        auth_state = await auth_session_provider.ensure_auth_state(db, data_source)
        async with httpx.AsyncClient(timeout=15) as client:
            customers, auth_state = await self.fetch_customers(client, db, data_source, auth_state)
            customer_normalizer.upsert_customers(db, data_source, customers.items)
            db.commit()

            customer_records = list(
                db.scalars(select(Customer).where(Customer.data_source_id == data_source.id))
            )
            usage, auth_state = await self.fetch_usage(
                client,
                db,
                data_source,
                auth_state,
                customer_records,
            )
            usage_normalizer.upsert_usage(db, customer_records, usage, datetime.now(timezone.utc))
            db.commit()

            watched_customers = customer_records[:20]
            history_payloads: list[tuple[Customer, list[dict]]] = []
            for customer in watched_customers:
                history, auth_state = await self.fetch_balance_history(
                    client,
                    db,
                    data_source,
                    auth_state,
                    customer.external_user_id,
                )
                history_payloads.append((customer, history))

            captured_at = datetime.now(timezone.utc)
            for customer, history in history_payloads:
                balance_history_normalizer.upsert_history(db, customer, history, captured_at)
            db.commit()
        return {
            "customers": len(customers.items),
            "usage_users": len(customer_records),
            "history_users": len(watched_customers),
        }

    async def fetch_customers(
        self,
        client: httpx.AsyncClient,
        db: Session,
        data_source: DataSource,
        auth_state: dict,
    ) -> tuple[CollectResult, dict]:
        items: list[dict] = []
        current_auth_state = auth_state
        page = 1
        while True:
            payload, current_auth_state = await self.request_json_with_auth(
                client,
                db,
                data_source,
                current_auth_state,
                "GET",
                f"{data_source.base_url.rstrip('/')}/api/v1/admin/users",
                params={
                    "page": page,
                    "page_size": 100,
                    "include_subscriptions": "true",
                    "sort_by": "balance",
                    "sort_order": "desc",
                    "timezone": data_source.timezone,
                },
            )
            data = payload.get("data", {})
            page_items = data.get("items", [])
            if not page_items:
                break
            items.extend(page_items)
            if page >= data.get("pages", page):
                break
            page += 1
        return CollectResult(items=items, meta={"pages": page}), current_auth_state

    async def fetch_usage(
        self,
        client: httpx.AsyncClient,
        db: Session,
        data_source: DataSource,
        auth_state: dict,
        customers: list[Customer],
    ) -> tuple[dict, dict]:
        usage_stats: dict = {}
        current_auth_state = auth_state
        user_ids = [customer.external_user_id for customer in customers]
        for index in range(0, len(user_ids), 100):
            batch = user_ids[index : index + 100]
            payload, current_auth_state = await self.request_json_with_auth(
                client,
                db,
                data_source,
                current_auth_state,
                "POST",
                f"{data_source.base_url.rstrip('/')}/api/v1/admin/dashboard/users-usage",
                json={"user_ids": batch},
            )
            usage_stats.update(payload.get("data", {}).get("stats", {}))
        return usage_stats, current_auth_state

    async def fetch_balance_history(
        self,
        client: httpx.AsyncClient,
        db: Session,
        data_source: DataSource,
        auth_state: dict,
        external_user_id: int,
    ) -> tuple[list[dict], dict]:
        payload, current_auth_state = await self.request_json_with_auth(
            client,
            db,
            data_source,
            auth_state,
            "GET",
            f"{data_source.base_url.rstrip('/')}/api/v1/admin/users/{external_user_id}/balance-history",
            params={"page": 1, "page_size": 15, "timezone": data_source.timezone},
        )
        return payload.get("data", {}).get("items", []), current_auth_state


own_sub2api_admin_collector = OwnSub2ApiAdminCollector()
