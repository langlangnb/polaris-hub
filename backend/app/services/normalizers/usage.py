from datetime import datetime

from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerUsageSnapshot


class UsageNormalizer:
    def upsert_usage(
        self,
        db: Session,
        customers: list[Customer],
        usage_stats: dict,
        captured_at: datetime,
    ) -> None:
        for customer in customers:
            stats = usage_stats.get(str(customer.external_user_id)) or usage_stats.get(customer.external_user_id)
            if not stats:
                continue
            db.add(
                CustomerUsageSnapshot(
                    customer_id=customer.id,
                    today_actual_cost=float(stats.get("today_actual_cost", 0)),
                    total_actual_cost=float(stats.get("total_actual_cost", 0)),
                    by_platform_json=stats.get("by_platform", []),
                    captured_at=captured_at,
                )
            )


usage_normalizer = UsageNormalizer()
