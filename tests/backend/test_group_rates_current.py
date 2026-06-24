from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes.group_rates import get_current_group_rates
from app.models.base import Base
from app.models.data_source import DataSource
from app.models.group_rate import GroupRateSnapshot
from app.models.sync_log import SyncLog


def test_current_group_rates_returns_only_latest_snapshot_per_group() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    with session_factory() as db:
        older = datetime(2026, 6, 21, 10, 0, 0)
        newer = older + timedelta(minutes=1)
        db.add(
            DataSource(
                id=1,
                name="source-a",
                source_kind="upstream_rate",
                platform="newapi",
                base_url="https://example.com",
                timezone="Asia/Shanghai",
                is_enabled=True,
                health_status="healthy",
            )
        )
        db.add_all(
            [
                GroupRateSnapshot(
                    data_source_id=1,
                    group_external_id="g1",
                    group_name="default",
                    group_desc="",
                    platform_name="newapi",
                    rate_multiplier=1,
                    status="active",
                    captured_at=older,
                    raw_payload_json={},
                ),
                GroupRateSnapshot(
                    data_source_id=1,
                    group_external_id="g1",
                    group_name="default",
                    group_desc="",
                    platform_name="newapi",
                    rate_multiplier=2,
                    status="active",
                    captured_at=newer,
                    raw_payload_json={},
                ),
                GroupRateSnapshot(
                    data_source_id=1,
                    group_external_id="g2",
                    group_name="vip",
                    group_desc="",
                    platform_name="newapi",
                    rate_multiplier=3,
                    status="active",
                    captured_at=newer,
                    raw_payload_json={},
                ),
            ]
        )
        db.commit()

        rows = get_current_group_rates(db)

        assert len(rows) == 2
        assert {(row.group_external_id, float(row.rate_multiplier)) for row in rows} == {
            ("g1", 2.0),
            ("g2", 3.0),
        }
        diff_row = next(row for row in rows if row.group_external_id == "g1")
        assert diff_row.previous_rate_multiplier == 1.0
        assert diff_row.rate_change == 1.0
        assert diff_row.rate_change_percent == 100.0
        assert diff_row.rate_change_direction == "up"


def test_current_group_rates_hides_delisted_groups_from_older_batches() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    with session_factory() as db:
        first_batch = datetime(2026, 6, 21, 10, 0, 0)
        second_batch = first_batch + timedelta(minutes=5)
        db.add(
            DataSource(
                id=1,
                name="source-a",
                source_kind="upstream_rate",
                platform="newapi",
                base_url="https://example.com",
                timezone="Asia/Shanghai",
                is_enabled=True,
                health_status="healthy",
            )
        )
        db.add_all(
            [
                GroupRateSnapshot(
                    data_source_id=1,
                    group_external_id="g1",
                    group_name="default",
                    group_desc="",
                    platform_name="newapi",
                    rate_multiplier=1,
                    status="active",
                    captured_at=first_batch,
                    raw_payload_json={},
                ),
                GroupRateSnapshot(
                    data_source_id=1,
                    group_external_id="g2",
                    group_name="vip",
                    group_desc="",
                    platform_name="newapi",
                    rate_multiplier=3,
                    status="active",
                    captured_at=first_batch,
                    raw_payload_json={},
                ),
                GroupRateSnapshot(
                    data_source_id=1,
                    group_external_id="g1",
                    group_name="default",
                    group_desc="",
                    platform_name="newapi",
                    rate_multiplier=2,
                    status="active",
                    captured_at=second_batch,
                    raw_payload_json={},
                ),
            ]
        )
        db.add_all(
            [
                SyncLog(
                    data_source_id=1,
                    sync_type="group_rates",
                    status="success",
                    started_at=first_batch,
                    finished_at=first_batch,
                    response_meta_json={"count": 2},
                ),
                SyncLog(
                    data_source_id=1,
                    sync_type="group_rates",
                    status="success",
                    started_at=second_batch,
                    finished_at=second_batch,
                    response_meta_json={"count": 1},
                ),
            ]
        )
        db.commit()

        rows = get_current_group_rates(db)

        assert len(rows) == 1
        assert rows[0].group_external_id == "g1"
        assert float(rows[0].rate_multiplier) == 2.0


def test_current_group_rates_returns_empty_when_latest_success_batch_has_zero_groups() -> None:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    with session_factory() as db:
        batch_time = datetime(2026, 6, 21, 10, 0, 0)
        db.add(
            DataSource(
                id=1,
                name="source-a",
                source_kind="upstream_rate",
                platform="newapi",
                base_url="https://example.com",
                timezone="Asia/Shanghai",
                is_enabled=True,
                health_status="healthy",
            )
        )
        db.add(
            GroupRateSnapshot(
                data_source_id=1,
                group_external_id="g1",
                group_name="default",
                group_desc="",
                platform_name="newapi",
                rate_multiplier=1,
                status="active",
                captured_at=batch_time,
                raw_payload_json={},
            )
        )
        db.add_all(
            [
                SyncLog(
                    data_source_id=1,
                    sync_type="group_rates",
                    status="success",
                    started_at=batch_time,
                    finished_at=batch_time,
                    response_meta_json={"count": 1},
                ),
                SyncLog(
                    data_source_id=1,
                    sync_type="group_rates",
                    status="success",
                    started_at=batch_time + timedelta(minutes=5),
                    finished_at=batch_time + timedelta(minutes=5),
                    response_meta_json={"count": 0},
                ),
            ]
        )
        db.commit()

        rows = get_current_group_rates(db)

        assert rows == []
