from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.alert import AlertEvent
from app.models.customer import Customer
from app.models.data_source import DataSource
from app.models.pool import PoolAccountMetricSnapshot, PoolAccountSnapshot, PoolDbSource
from app.schemas.dashboard import DashboardOverview


class DashboardService:
    def overview(self, db: Session) -> DashboardOverview:
        total_customers = db.scalar(select(func.count(Customer.id))) or 0
        active_alerts = db.scalar(
            select(func.count(AlertEvent.id)).where(AlertEvent.status.in_(["new", "sent", "failed"]))
        ) or 0
        low_balance_customers = db.scalar(
            select(func.count(Customer.id)).where(Customer.balance <= 0)
        ) or 0
        data_sources_total = db.scalar(select(func.count(DataSource.id))) or 0
        data_sources_error = db.scalar(
            select(func.count(DataSource.id)).where(DataSource.health_status == "error")
        ) or 0
        pool_sources_total = db.scalar(select(func.count(PoolDbSource.id))) or 0
        pool_accounts_total = db.scalar(select(func.count(PoolAccountSnapshot.id))) or 0
        pool_accounts_warning = db.scalar(
            select(func.count(PoolAccountMetricSnapshot.id)).where(
                PoolAccountMetricSnapshot.capacity_status.in_(["warning", "tight", "circuit_open"])
            )
        ) or 0
        return DashboardOverview(
            total_customers=int(total_customers),
            active_alerts=int(active_alerts),
            low_balance_customers=int(low_balance_customers),
            data_sources_total=int(data_sources_total),
            data_sources_error=int(data_sources_error),
            pool_sources_total=int(pool_sources_total),
            pool_accounts_total=int(pool_accounts_total),
            pool_accounts_warning=int(pool_accounts_warning),
        )


dashboard_service = DashboardService()
