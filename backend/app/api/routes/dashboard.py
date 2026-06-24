from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import AdminUser
from app.core.database import get_db
from app.schemas.dashboard import DashboardOverview
from app.services.dashboard import dashboard_service


router = APIRouter(dependencies=[AdminUser])


@router.get("/overview", response_model=DashboardOverview)
def overview(db: Session = Depends(get_db)) -> DashboardOverview:
    return dashboard_service.overview(db)
