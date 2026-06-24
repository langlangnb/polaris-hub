import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.alert import AlertEvent, AlertRule
from app.models.base import Base
from app.models.customer import Customer, CustomerUsageSnapshot
from app.models.data_source import DataSource
from app.models.group_rate import GroupRateSnapshot
from app.models.sync_log import SyncLog
from app.services.rules.alert_engine import alert_rule_engine


def create_session_factory():
    engine = create_engine(
        "sqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)
    return session_local


def create_data_source(
    source_id: int,
    name: str,
    source_kind: str = "own_customer",
    platform: str = "sub2api",
) -> DataSource:
    return DataSource(
        id=source_id,
        name=name,
        source_kind=source_kind,
        platform=platform,
        base_url=f"https://{name}.example.com",
        timezone="Asia/Shanghai",
        is_enabled=True,
        health_status="healthy",
    )


def test_predicted_depletion_rule_is_batch_evaluated_and_respects_cooldown() -> None:
    session_factory = create_session_factory()
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        db.add_all(
            [
                create_data_source(1, "own"),
                Customer(
                    id=1,
                    data_source_id=1,
                    external_user_id=101,
                    email="warning@example.com",
                    username="warning",
                    role="user",
                    status="active",
                    balance=2,
                    total_recharged=20,
                    concurrency_limit=3,
                    current_concurrency=0,
                    allowed_groups_json=["gpt"],
                    raw_payload_json={},
                ),
                Customer(
                    id=2,
                    data_source_id=1,
                    external_user_id=102,
                    email="healthy@example.com",
                    username="healthy",
                    role="user",
                    status="active",
                    balance=20,
                    total_recharged=50,
                    concurrency_limit=3,
                    current_concurrency=0,
                    allowed_groups_json=["claude"],
                    raw_payload_json={},
                ),
                CustomerUsageSnapshot(
                    customer_id=1,
                    today_actual_cost=2,
                    total_actual_cost=10,
                    by_platform_json={"gpt": 2},
                    captured_at=now,
                ),
                CustomerUsageSnapshot(
                    customer_id=1,
                    today_actual_cost=2,
                    total_actual_cost=8,
                    by_platform_json={"gpt": 2},
                    captured_at=now - timedelta(days=1),
                ),
                CustomerUsageSnapshot(
                    customer_id=2,
                    today_actual_cost=1,
                    total_actual_cost=5,
                    by_platform_json={"claude": 1},
                    captured_at=now,
                ),
                AlertRule(
                    id=1,
                    name="预测不足",
                    target_scope_json={},
                    trigger_type="predicted_depletion",
                    severity="warning",
                    config_json={"days": 3, "remain_days_threshold": 1},
                    cooldown_minutes=30,
                    channel_json={"type": "in_app"},
                    is_enabled=True,
                ),
            ]
        )
        db.commit()

        created_first = asyncio.run(alert_rule_engine.evaluate(db))
        created_second = asyncio.run(alert_rule_engine.evaluate(db))
        alerts = list(db.scalars(select(AlertEvent).order_by(AlertEvent.id.asc())))

    assert created_first == 1
    assert created_second == 0
    assert len(alerts) == 1
    assert alerts[0].entity_type == "customer"
    assert alerts[0].entity_key == "1"
    assert alerts[0].payload_json["avg_daily_cost"] == 2.0
    assert alerts[0].payload_json["remain_days"] == 1.0


def test_rate_change_rule_batches_latest_two_snapshots_per_data_source_group() -> None:
    session_factory = create_session_factory()
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        db.add_all(
            [
                create_data_source(1, "up-a", source_kind="upstream_rate"),
                create_data_source(2, "up-b", source_kind="upstream_rate"),
                GroupRateSnapshot(
                    data_source_id=1,
                    group_name="gpt",
                    group_external_id="gpt",
                    group_desc="GPT",
                    platform_name="openai",
                    rate_multiplier=1.2,
                    status="active",
                    captured_at=now - timedelta(minutes=5),
                    raw_payload_json={},
                ),
                GroupRateSnapshot(
                    data_source_id=1,
                    group_name="gpt",
                    group_external_id="gpt",
                    group_desc="GPT",
                    platform_name="openai",
                    rate_multiplier=1.8,
                    status="active",
                    captured_at=now,
                    raw_payload_json={},
                ),
                GroupRateSnapshot(
                    data_source_id=2,
                    group_name="gpt",
                    group_external_id="gpt",
                    group_desc="GPT",
                    platform_name="openai",
                    rate_multiplier=1.5,
                    status="active",
                    captured_at=now - timedelta(minutes=5),
                    raw_payload_json={},
                ),
                GroupRateSnapshot(
                    data_source_id=2,
                    group_name="gpt",
                    group_external_id="gpt",
                    group_desc="GPT",
                    platform_name="openai",
                    rate_multiplier=1.5,
                    status="active",
                    captured_at=now,
                    raw_payload_json={},
                ),
                AlertRule(
                    id=2,
                    name="倍率变化",
                    target_scope_json={},
                    trigger_type="rate_change",
                    severity="high",
                    config_json={},
                    cooldown_minutes=30,
                    channel_json={"type": "in_app"},
                    is_enabled=True,
                ),
            ]
        )
        db.commit()

        created_first = asyncio.run(alert_rule_engine.evaluate(db))
        created_second = asyncio.run(alert_rule_engine.evaluate(db))
        alerts = list(
            db.scalars(
                select(AlertEvent)
                .where(AlertEvent.alert_rule_id == 2)
                .order_by(AlertEvent.id.asc())
            )
        )

    assert created_first == 1
    assert created_second == 0
    assert len(alerts) == 1
    assert alerts[0].entity_type == "group_rate"
    assert alerts[0].entity_key == "1:gpt"
    assert alerts[0].payload_json["previous"] == 1.2
    assert alerts[0].payload_json["latest"] == 1.8


def test_sync_failure_rule_dedupes_same_source_and_sync_type() -> None:
    session_factory = create_session_factory()
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        db.add_all(
            [
                create_data_source(1, "upstream-a", source_kind="upstream_rate"),
                create_data_source(2, "upstream-b", source_kind="upstream_rate"),
                SyncLog(
                    data_source_id=1,
                    sync_type="group_rates",
                    status="failed",
                    started_at=now,
                    finished_at=now,
                    error_message="timeout",
                ),
                SyncLog(
                    data_source_id=1,
                    sync_type="group_rates",
                    status="failed",
                    started_at=now - timedelta(minutes=3),
                    finished_at=now - timedelta(minutes=3),
                    error_message="older timeout",
                ),
                SyncLog(
                    data_source_id=2,
                    sync_type="source_balance",
                    status="failed",
                    started_at=now - timedelta(minutes=1),
                    finished_at=now - timedelta(minutes=1),
                    error_message="login expired",
                ),
                AlertRule(
                    id=3,
                    name="同步失败",
                    target_scope_json={},
                    trigger_type="sync_failure",
                    severity="warning",
                    config_json={},
                    cooldown_minutes=30,
                    channel_json={"type": "in_app"},
                    is_enabled=True,
                ),
            ]
        )
        db.commit()

        created_first = asyncio.run(alert_rule_engine.evaluate(db))
        created_second = asyncio.run(alert_rule_engine.evaluate(db))
        alerts = list(
            db.scalars(
                select(AlertEvent)
                .where(AlertEvent.alert_rule_id == 3)
                .order_by(AlertEvent.entity_key.asc())
            )
        )

    assert created_first == 2
    assert created_second == 0
    assert len(alerts) == 2
    assert [alert.entity_key for alert in alerts] == ["1:group_rates", "2:source_balance"]
    assert alerts[0].message == "timeout"
    assert alerts[1].message == "login expired"
