from fastapi import APIRouter

from app.api.routes import alerts, auth, customers, dashboard, data_sources, group_rates, pool, sync_logs, tags


api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(data_sources.router, prefix="/data-sources", tags=["data-sources"])
api_router.include_router(customers.router, prefix="/customers", tags=["customers"])
api_router.include_router(tags.router, prefix="/tags", tags=["tags"])
api_router.include_router(tags.tag_rule_router, prefix="/tag-rules", tags=["tag-rules"])
api_router.include_router(alerts.alert_rule_router, prefix="/alert-rules", tags=["alert-rules"])
api_router.include_router(alerts.alert_router, prefix="/alerts", tags=["alerts"])
api_router.include_router(group_rates.router, prefix="/group-rates", tags=["group-rates"])
api_router.include_router(pool.router, prefix="/pool", tags=["pool"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
api_router.include_router(sync_logs.router, prefix="/sync-logs", tags=["sync-logs"])
