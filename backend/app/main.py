import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.jobs.scheduler import scheduler_service


logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging()
    if settings.sqlite_database_path is not None:
        logger.info("using sqlite database: %s", settings.sqlite_database_path)
    if settings.scheduler_enabled:
        scheduler_service.start()
    else:
        logger.info("scheduler disabled by configuration")
    try:
        yield
    finally:
        if settings.scheduler_enabled:
            scheduler_service.shutdown()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.api_prefix)


@app.get("/health", tags=["system"])
def health() -> dict[str, object]:
    sqlite_path = settings.sqlite_database_path
    return {
        "status": "ok",
        "database_url": settings.resolved_database_url,
        "sqlite_path": str(sqlite_path) if sqlite_path else None,
        "sqlite_exists": sqlite_path.exists() if sqlite_path else None,
        "scheduler_enabled": settings.scheduler_enabled,
        "scheduler_running": scheduler_service.scheduler.running,
    }
