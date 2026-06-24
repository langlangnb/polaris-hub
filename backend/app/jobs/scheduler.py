import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from threading import Lock

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.jobs.alert_eval import evaluate_rules
from app.jobs.customer_sync import sync_own_customers
from app.jobs.group_rate_sync import sync_group_rates
from app.jobs.pool_dispatch import run_pool_auto_recover, run_pool_metrics_refresh, run_pool_source_sync
from app.jobs.source_balance_sync import sync_source_balance_once
from app.models.data_source import DataSource
from app.models.pool import PoolDbSource
from app.models.sync_log import SyncLog


logger = logging.getLogger(__name__)

IS_SQLITE_BACKEND = settings.sqlite_database_path is not None
CUSTOMER_SYNC_CONCURRENCY = 1 if IS_SQLITE_BACKEND else 2
GROUP_RATE_SYNC_CONCURRENCY = 1 if IS_SQLITE_BACKEND else 4
SOURCE_BALANCE_SYNC_CONCURRENCY = 1 if IS_SQLITE_BACKEND else 4
POOL_SOURCE_SYNC_INTERVAL_SECONDS = 120 if IS_SQLITE_BACKEND else 60
POOL_METRICS_INTERVAL_SECONDS = 5 if IS_SQLITE_BACKEND else 10
SQLITE_JOB_LOCKS = {
    "default": Lock(),
    "pool_source": Lock(),
    "pool_metrics": Lock(),
}


class SchedulerService:
    def __init__(self) -> None:
        self.scheduler = BackgroundScheduler(timezone=settings.timezone)

    def start(self) -> None:
        if self.scheduler.running:
            return
        recovered = self._recover_running_sync_logs()
        self._register_jobs()
        self.scheduler.start()
        logger.info(
            "scheduler started with timezone=%s recovered_running_sync_logs=%s sqlite_mode=%s",
            settings.timezone,
            recovered,
            IS_SQLITE_BACKEND,
        )

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def _register_jobs(self) -> None:
        base_run_time = datetime.now(self.scheduler.timezone)
        customer_sync_first_run = base_run_time + timedelta(seconds=30 if IS_SQLITE_BACKEND else 0)
        group_rate_first_run = base_run_time + timedelta(seconds=6)
        source_balance_first_run = base_run_time
        rule_eval_first_run = base_run_time + timedelta(seconds=12)
        pool_source_first_run = base_run_time + timedelta(seconds=18)
        pool_metrics_first_run = base_run_time + timedelta(seconds=24)
        pool_recover_first_run = base_run_time + timedelta(seconds=30)
        self.scheduler.add_job(
            self.run_customer_sync_job,
            "interval",
            minutes=5,
            id="customer_sync",
            replace_existing=True,
            next_run_time=customer_sync_first_run,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.add_job(
            self.run_group_rate_sync_job,
            "interval",
            seconds=20,
            id="group_rate_sync",
            replace_existing=True,
            next_run_time=group_rate_first_run,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.add_job(
            self.run_source_balance_sync_job,
            "interval",
            seconds=15,
            id="source_balance_sync",
            replace_existing=True,
            next_run_time=source_balance_first_run,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.add_job(
            self.run_rule_eval_job,
            "interval",
            minutes=5,
            id="rule_eval",
            replace_existing=True,
            next_run_time=rule_eval_first_run,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.add_job(
            self.run_pool_source_sync_job,
            "interval",
            seconds=POOL_SOURCE_SYNC_INTERVAL_SECONDS,
            id="pool_source_sync",
            replace_existing=True,
            next_run_time=pool_source_first_run,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.add_job(
            self.run_pool_metrics_job,
            "interval",
            seconds=POOL_METRICS_INTERVAL_SECONDS,
            id="pool_metrics_refresh",
            replace_existing=True,
            next_run_time=pool_metrics_first_run,
            coalesce=True,
            max_instances=1,
        )
        self.scheduler.add_job(
            self.run_pool_recover_job,
            "interval",
            minutes=1,
            id="pool_auto_recover",
            replace_existing=True,
            next_run_time=pool_recover_first_run,
            coalesce=True,
            max_instances=1,
        )

    def _recover_running_sync_logs(self) -> int:
        db = SessionLocal()
        try:
            running_logs = list(db.scalars(select(SyncLog).where(SyncLog.status == "running")))
            if not running_logs:
                return 0

            finished_at = datetime.now(timezone.utc)
            for log in running_logs:
                log.status = "failed"
                log.finished_at = finished_at
                if not log.error_message:
                    log.error_message = "后台进程已重启，旧任务未正常结束，系统已自动标记为失败"
                db.add(log)
            db.commit()
            return len(running_logs)
        finally:
            db.close()

    def _run_serialized_if_needed(
        self,
        job_name: str,
        func: Callable[[], None],
        *,
        lock_group: str = "default",
    ) -> None:
        if not IS_SQLITE_BACKEND:
            func()
            return

        lock = SQLITE_JOB_LOCKS.get(lock_group, SQLITE_JOB_LOCKS["default"])
        if not lock.acquire(blocking=False):
            logger.info("skip %s because another sqlite scheduler job is still running", job_name)
            return

        try:
            func()
        finally:
            lock.release()

    async def _run_async_data_source_job(
        self,
        source_ids: list[int],
        *,
        job_label: str,
        worker: Callable[[object, DataSource], Awaitable[object]],
        concurrency: int,
        require_credential: bool = False,
    ) -> None:
        if not source_ids:
            return

        semaphore = asyncio.Semaphore(max(1, concurrency))

        async def execute(source_id: int) -> None:
            async with semaphore:
                source_db = SessionLocal()
                tracked_source: DataSource | None = None
                try:
                    tracked_source = source_db.get(DataSource, source_id)
                    if tracked_source is None:
                        return
                    if require_credential and tracked_source.credential is None:
                        return
                    await worker(source_db, tracked_source)
                except Exception as exc:  # noqa: BLE001
                    source_db.rollback()
                    logger.warning(
                        "%s failed for source_id=%s name=%s: %s",
                        job_label,
                        source_id,
                        tracked_source.name if tracked_source is not None else "-",
                        exc,
                    )
                finally:
                    source_db.close()

        await asyncio.gather(*(execute(source_id) for source_id in source_ids))

    def run_customer_sync_job(self) -> None:
        def _job() -> None:
            db = SessionLocal()
            try:
                source_ids = list(
                    db.scalars(
                        select(DataSource.id).where(
                            DataSource.is_enabled.is_(True),
                            DataSource.source_kind == "own_customer",
                        )
                    )
                )
            finally:
                db.close()
            asyncio.run(
                self._run_async_data_source_job(
                    source_ids,
                    job_label="customer sync",
                    worker=sync_own_customers,
                    concurrency=CUSTOMER_SYNC_CONCURRENCY,
                )
            )

        self._run_serialized_if_needed("customer sync", _job)

    def run_group_rate_sync_job(self) -> None:
        def _job() -> None:
            db = SessionLocal()
            try:
                source_ids = list(
                    db.scalars(
                        select(DataSource.id).where(
                            DataSource.is_enabled.is_(True),
                            DataSource.source_kind == "upstream_rate",
                        )
                    )
                )
            finally:
                db.close()
            asyncio.run(
                self._run_async_data_source_job(
                    source_ids,
                    job_label="group rate sync",
                    worker=sync_group_rates,
                    concurrency=GROUP_RATE_SYNC_CONCURRENCY,
                )
            )

        self._run_serialized_if_needed("group rate sync", _job)

    def run_source_balance_sync_job(self) -> None:
        def _job() -> None:
            db = SessionLocal()
            try:
                source_ids = list(
                    db.scalars(select(DataSource.id).where(DataSource.is_enabled.is_(True)))
                )
            finally:
                db.close()
            asyncio.run(
                self._run_async_data_source_job(
                    source_ids,
                    job_label="source balance sync",
                    worker=sync_source_balance_once,
                    concurrency=SOURCE_BALANCE_SYNC_CONCURRENCY,
                    require_credential=True,
                )
            )

        self._run_serialized_if_needed("source balance sync", _job)

    def run_rule_eval_job(self) -> None:
        def _job() -> None:
            db = SessionLocal()
            try:
                asyncio.run(evaluate_rules(db))
            finally:
                db.close()

        self._run_serialized_if_needed("rule eval", _job)

    def run_pool_source_sync_job(self) -> None:
        def _job() -> None:
            db = SessionLocal()
            try:
                sources = list(
                    db.scalars(select(PoolDbSource).where(PoolDbSource.is_enabled.is_(True)))
                )
            finally:
                db.close()

            for source in sources:
                source_db = SessionLocal()
                try:
                    tracked_source = source_db.get(PoolDbSource, source.id)
                    if tracked_source is None:
                        continue
                    run_pool_source_sync(source_db, tracked_source, refresh_metrics=False)
                except Exception as exc:  # noqa: BLE001
                    source_db.rollback()
                    logger.warning("pool source sync failed for source_id=%s: %s", source.id, exc)
                finally:
                    source_db.close()

        self._run_serialized_if_needed("pool source sync", _job, lock_group="pool_source")

    def run_pool_metrics_job(self) -> None:
        def _job() -> None:
            db = SessionLocal()
            try:
                sources = list(
                    db.scalars(select(PoolDbSource).where(PoolDbSource.is_enabled.is_(True)))
                )
            finally:
                db.close()

            for source in sources:
                source_db = SessionLocal()
                try:
                    tracked_source = source_db.get(PoolDbSource, source.id)
                    if tracked_source is None:
                        continue
                    run_pool_metrics_refresh(source_db, tracked_source)
                except Exception as exc:  # noqa: BLE001
                    source_db.rollback()
                    logger.warning("pool metrics refresh failed for source_id=%s: %s", source.id, exc)
                finally:
                    source_db.close()

        self._run_serialized_if_needed("pool metrics refresh", _job, lock_group="pool_metrics")

    def run_pool_recover_job(self) -> None:
        def _job() -> None:
            db = SessionLocal()
            try:
                sources = list(
                    db.scalars(select(PoolDbSource).where(PoolDbSource.is_enabled.is_(True)))
                )
            finally:
                db.close()

            for source in sources:
                source_db = SessionLocal()
                try:
                    tracked_source = source_db.get(PoolDbSource, source.id)
                    if tracked_source is None:
                        continue
                    run_pool_auto_recover(source_db, tracked_source)
                except Exception as exc:  # noqa: BLE001
                    source_db.rollback()
                    logger.warning("pool auto recover failed for source_id=%s: %s", source.id, exc)
                finally:
                    source_db.close()

        self._run_serialized_if_needed("pool auto recover", _job, lock_group="pool_metrics")


scheduler_service = SchedulerService()
