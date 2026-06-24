from pydantic import BaseModel


class DashboardOverview(BaseModel):
    total_customers: int
    active_alerts: int
    low_balance_customers: int
    data_sources_total: int
    data_sources_error: int
    pool_sources_total: int = 0
    pool_accounts_total: int = 0
    pool_accounts_warning: int = 0
