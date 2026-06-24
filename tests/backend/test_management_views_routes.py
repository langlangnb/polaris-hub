import asyncio
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.alert import AlertEvent, AlertRule
from app.models.base import Base
from app.models.customer import Customer, CustomerTagAssignment, CustomerUsageSnapshot
from app.models.data_source import DataSource, SourceCredential
from app.models.sync_log import SyncLog
from app.models.tag_rule import TagDefinition
from app.services.credentials import CredentialCipher
from app.services.rules.alert_engine import alert_rule_engine


def create_client():
    engine = create_engine(
        "sqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)

    def override_get_db():
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    return client, testing_session_local


def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        f"{settings.api_prefix}/auth/login",
        json={"username": settings.admin_username, "password": settings.admin_password},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def create_source() -> DataSource:
    source = DataSource(
        id=1,
        name="own",
        source_kind="own_customer",
        platform="sub2api",
        base_url="https://example.com",
        timezone="Asia/Shanghai",
        is_enabled=True,
        health_status="healthy",
    )
    source.credential = SourceCredential(
        username="admin",
        password_encrypted=CredentialCipher.encrypt("secret"),
        auth_mode="bearer",
        auth_state_json={"access_token": "x"},
    )
    return source


def test_customers_route_returns_paginated_prediction_health_and_summary() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        source = create_source()
        warning_customer = Customer(
            id=1,
            data_source_id=1,
            external_user_id=1001,
            email="warning@example.com",
            username="warning",
            role="user",
            status="active",
            balance=2,
            total_recharged=20,
            concurrency_limit=5,
            current_concurrency=1,
            allowed_groups_json=["gpt"],
            raw_payload_json={},
        )
        healthy_customer = Customer(
            id=2,
            data_source_id=1,
            external_user_id=1002,
            email="healthy@example.com",
            username="healthy",
            role="user",
            status="active",
            balance=10,
            total_recharged=30,
            concurrency_limit=5,
            current_concurrency=0,
            allowed_groups_json=["claude"],
            raw_payload_json={},
        )
        usage = CustomerUsageSnapshot(
            customer_id=1,
            today_actual_cost=3,
            total_actual_cost=10,
            by_platform_json={"gpt": 3},
            captured_at=now,
        )
        db.add_all([source, warning_customer, healthy_customer, usage])
        db.commit()

    response = client.get(
        f"{settings.api_prefix}/customers",
        headers=headers,
        params={"page": 2, "page_size": 1},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 2
    assert payload["page"] == 2
    assert payload["page_size"] == 1
    assert payload["total_pages"] == 2
    assert payload["summary"] == {
        "healthy": 1,
        "low": 0,
        "warning": 1,
        "empty": 0,
        "active_today": 1,
    }
    row = payload["items"][0]
    assert row["email"] == "warning@example.com"
    assert row["today_actual_cost"] == 3.0
    assert row["total_actual_cost"] == 10.0
    assert row["avg_daily_cost_3d"] == 3.0
    assert row["predicted_remain_days"] == 2 / 3
    assert row["balance_health"] == "warning"
    app.dependency_overrides.clear()


def test_customer_detail_uses_same_prediction_health_rule_as_list() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        source = create_source()
        customer = Customer(
            id=1,
            data_source_id=1,
            external_user_id=1001,
            email="low@example.com",
            username="low",
            role="user",
            status="active",
            balance=6,
            total_recharged=50,
            concurrency_limit=3,
            current_concurrency=0,
            allowed_groups_json=["gpt"],
            raw_payload_json={},
        )
        db.add_all(
            [
                source,
                customer,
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
                    customer_id=1,
                    today_actual_cost=2,
                    total_actual_cost=6,
                    by_platform_json={"gpt": 2},
                    captured_at=now - timedelta(days=2),
                ),
            ]
        )
        db.commit()

    list_response = client.get(f"{settings.api_prefix}/customers", headers=headers)
    detail_response = client.get(f"{settings.api_prefix}/customers/1", headers=headers)

    assert list_response.status_code == 200
    assert detail_response.status_code == 200
    list_item = list_response.json()["items"][0]
    detail_item = detail_response.json()
    assert list_item["balance_health"] == "low"
    assert detail_item["balance_health"] == list_item["balance_health"]
    assert detail_item["avg_daily_cost_3d"] == list_item["avg_daily_cost_3d"] == 2.0
    assert detail_item["predicted_remain_days"] == list_item["predicted_remain_days"] == 3.0
    app.dependency_overrides.clear()


def test_manual_tags_post_is_idempotent_and_delete_soft_releases_all() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)

    with session_factory() as db:
        source = create_source()
        customer = Customer(
            id=1,
            data_source_id=1,
            external_user_id=1001,
            email="tag@example.com",
            username="tagger",
            role="user",
            status="active",
            balance=5,
            total_recharged=20,
            concurrency_limit=1,
            current_concurrency=0,
            allowed_groups_json=["gpt"],
            raw_payload_json={},
        )
        tag = TagDefinition(
            id=1,
            code="vip",
            name="VIP",
            color="gold",
            tag_source="manual",
            is_enabled=True,
        )
        db.add_all([source, customer, tag])
        db.commit()

    first_response = client.post(
        f"{settings.api_prefix}/customers/1/manual-tags",
        headers=headers,
        json={"tag_definition_id": 1},
    )
    second_response = client.post(
        f"{settings.api_prefix}/customers/1/manual-tags",
        headers=headers,
        json={"tag_definition_id": 1},
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    with session_factory() as db:
        assignments = list(
            db.scalars(
                select(CustomerTagAssignment).where(
                    CustomerTagAssignment.customer_id == 1,
                    CustomerTagAssignment.tag_definition_id == 1,
                    CustomerTagAssignment.assign_source == "manual",
                )
            )
        )
        assert len(assignments) == 1
        db.add(
            CustomerTagAssignment(
                customer_id=1,
                tag_definition_id=1,
                assign_source="manual",
                assigned_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

    delete_response = client.delete(
        f"{settings.api_prefix}/customers/1/manual-tags/1",
        headers=headers,
    )
    assert delete_response.status_code == 200

    with session_factory() as db:
        assignments = list(
            db.scalars(
                select(CustomerTagAssignment).where(
                    CustomerTagAssignment.customer_id == 1,
                    CustomerTagAssignment.tag_definition_id == 1,
                    CustomerTagAssignment.assign_source == "manual",
                )
            )
        )
        assert len(assignments) == 2
        assert all(item.released_at is not None for item in assignments)

    app.dependency_overrides.clear()


def test_alerts_route_supports_filters_and_rule_name() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)

    with session_factory() as db:
        rule = AlertRule(
            id=1,
            name="余额不足",
            target_scope_json={},
            trigger_type="fixed_threshold",
            severity="high",
            config_json={},
            cooldown_minutes=30,
            channel_json={},
            is_enabled=True,
        )
        alert = AlertEvent(
            id=1,
            alert_rule_id=1,
            entity_type="customer",
            entity_key="user@example.com",
            dedupe_key="a1",
            severity="high",
            title="客户余额过低",
            message="余额不足",
            payload_json={},
            status="new",
            triggered_at=datetime.now(timezone.utc),
        )
        db.add_all([rule, alert])
        db.commit()

    response = client.get(
        f"{settings.api_prefix}/alerts",
        headers=headers,
        params={"severity": "high", "entity_type": "customer"},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["rule_name"] == "余额不足"
    assert row["entity_type"] == "customer"
    app.dependency_overrides.clear()


def test_alert_rule_engine_creates_upstream_low_balance_alert_and_cooldown() -> None:
    client, session_factory = create_client()
    auth_headers(client)
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        source = DataSource(
            id=10,
            name="上游余额源",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://upstream.example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
            cached_balance_amount=Decimal("3.2"),
            cached_balance_raw=Decimal("3.2"),
            cached_balance_unit="balance",
            cached_balance_updated_at=now,
        )
        rule = AlertRule(
            id=9,
            name="上游余额低于 5 告警",
            target_scope_json={},
            trigger_type="upstream_low_balance",
            severity="warning",
            config_json={"threshold": 5},
            cooldown_minutes=30,
            channel_json={"type": "in_app"},
            is_enabled=True,
        )
        db.add_all([source, rule])
        db.commit()

        created_first = asyncio.run(alert_rule_engine.evaluate(db))
        created_second = asyncio.run(alert_rule_engine.evaluate(db))
        alerts = list(db.scalars(select(AlertEvent).where(AlertEvent.alert_rule_id == 9)))

    assert created_first == 1
    assert created_second == 0
    assert len(alerts) == 1
    assert alerts[0].entity_type == "data_source"
    assert alerts[0].entity_key == "10"
    assert alerts[0].dedupe_key == "upstream_low_balance:10"
    assert alerts[0].payload_json["threshold"] == 5
    assert alerts[0].payload_json["data_source_name"] == "上游余额源"
    app.dependency_overrides.clear()


def test_alert_summary_counts_upstream_low_balance() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)

    with session_factory() as db:
        rule = AlertRule(
            id=5,
            name="上游余额不足",
            target_scope_json={},
            trigger_type="upstream_low_balance",
            severity="high",
            config_json={"threshold": 3},
            cooldown_minutes=30,
            channel_json={"type": "in_app"},
            is_enabled=True,
        )
        db.add(rule)
        db.flush()
        db.add_all(
            [
                AlertEvent(
                    alert_rule_id=5,
                    entity_type="data_source",
                    entity_key="12",
                    dedupe_key="upstream_low_balance:12",
                    severity="high",
                    title="上游余额不足 - A",
                    message="A 当前余额 1.2，低于阈值 3",
                    payload_json={},
                    status="new",
                    triggered_at=datetime.now(timezone.utc),
                ),
                AlertEvent(
                    alert_rule_id=5,
                    entity_type="data_source",
                    entity_key="13",
                    dedupe_key="upstream_low_balance:13",
                    severity="critical",
                    title="上游余额不足 - B",
                    message="B 当前余额 0，低于阈值 3",
                    payload_json={},
                    status="resolved",
                    triggered_at=datetime.now(timezone.utc),
                ),
            ]
        )
        db.commit()

    response = client.get(f"{settings.api_prefix}/alerts/summary", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 2
    assert payload["unresolved"] == 1
    assert payload["critical"] == 2
    assert payload["data_source"] == 2
    assert payload["upstream_low_balance"] == 2
    app.dependency_overrides.clear()


def test_sync_logs_route_returns_duration_and_data_source_name() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)

    with session_factory() as db:
        source = DataSource(
            id=2,
            name="上游 A",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        source.credential = SourceCredential(
            username="user",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "x"},
        )
        log = SyncLog(
            data_source_id=2,
            sync_type="group_rates",
            status="success",
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc) + timedelta(seconds=3),
            response_meta_json={"count": 10},
        )
        db.add_all([source, log])
        db.commit()

    response = client.get(f"{settings.api_prefix}/sync-logs", headers=headers)

    assert response.status_code == 200
    row = response.json()[0]
    assert row["data_source_name"] == "上游 A"
    assert row["duration_seconds"] == 3.0
    app.dependency_overrides.clear()
