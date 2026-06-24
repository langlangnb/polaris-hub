from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.jobs.scheduler import SchedulerService
from app.models.base import Base
from app.models.data_source import DataSource


def test_group_rate_scheduler_isolates_single_source_failure(monkeypatch) -> None:
    engine = create_engine(
        "sqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)

    with testing_session_local() as db:
        db.add_all(
            [
                DataSource(
                    id=1,
                    name="broken",
                    source_kind="upstream_rate",
                    platform="newapi",
                    base_url="https://broken.example.com",
                    timezone="Asia/Shanghai",
                    is_enabled=True,
                    health_status="healthy",
                ),
                DataSource(
                    id=2,
                    name="healthy",
                    source_kind="upstream_rate",
                    platform="sub2api",
                    base_url="https://healthy.example.com",
                    timezone="Asia/Shanghai",
                    is_enabled=True,
                    health_status="healthy",
                ),
            ]
        )
        db.commit()

    called_source_ids: list[int] = []

    async def fake_sync_group_rates(db, source):  # noqa: ANN001
        called_source_ids.append(source.id)
        if source.id == 1:
            raise RuntimeError("refresh failed")
        return {"count": 1}

    monkeypatch.setattr("app.jobs.scheduler.SessionLocal", testing_session_local)
    monkeypatch.setattr("app.jobs.scheduler.sync_group_rates", fake_sync_group_rates)

    SchedulerService().run_group_rate_sync_job()

    assert called_source_ids == [1, 2]
