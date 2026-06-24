from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import pool as pool_routes
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.base import Base
from app.models.pool import (
    PoolAccountMetricSnapshot,
    PoolAccountSnapshot,
    PoolDbSource,
    PoolDispatchEvent,
    PoolDispatchPolicy,
)
from app.services.credentials import CredentialCipher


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


def create_pool_source(source_id: int = 1, name: str = "Pool Source A") -> PoolDbSource:
    return PoolDbSource(
        id=source_id,
        name=name,
        platform="sub2api_db",
        host="127.0.0.1",
        port=5432,
        dbname="sub2api",
        username="postgres",
        password_encrypted=CredentialCipher.encrypt("secret"),
        sslmode="disable",
        connect_timeout_seconds=8,
        is_enabled=True,
        health_status="healthy",
    )


def add_source_policy(
    *,
    source_id: int,
    recover_after_minutes: int = 10,
    speed_weight: float = 30,
    stability_weight: float = 25,
    capacity_weight: float = 20,
    cost_weight: float = 10,
    priority_weight: float = 10,
    maturity_weight: float = 5,
    manual_weight_bias: float = 1,
    is_weight_override_enabled: bool = False,
) -> PoolDispatchPolicy:
    return PoolDispatchPolicy(
        pool_db_source_id=source_id,
        auto_circuit_enabled=True,
        recover_after_minutes=recover_after_minutes,
        slow_alert_threshold_ms=20000,
        slow_alert_count_threshold=4,
        circuit_threshold_ms=50000,
        speed_weight=speed_weight,
        stability_weight=stability_weight,
        capacity_weight=capacity_weight,
        cost_weight=cost_weight,
        priority_weight=priority_weight,
        maturity_weight=maturity_weight,
        manual_weight_bias=manual_weight_bias,
        is_weight_override_enabled=is_weight_override_enabled,
    )


def add_account_snapshot(
    *,
    snapshot_id: int,
    source_id: int,
    remote_account_id: int,
    name: str,
    platform: str,
    schedulable: bool,
    rate_multiplier: float,
    priority: int,
    concurrency: int,
    load_factor: int,
    status: str = "active",
    groups: list[str] | None = None,
    now: datetime,
) -> PoolAccountSnapshot:
    return PoolAccountSnapshot(
        id=snapshot_id,
        pool_db_source_id=source_id,
        remote_account_id=remote_account_id,
        name=name,
        platform=platform,
        type="cookie",
        status=status,
        schedulable=schedulable,
        rate_multiplier=rate_multiplier,
        priority=priority,
        concurrency=concurrency,
        load_factor=load_factor,
        group_names_json=groups or [],
        last_used_at=now,
        raw_payload_json={},
        synced_at=now,
    )


def add_metric_snapshot(
    *,
    snapshot_id: int,
    avg_first_token_ms_10: float,
    max_first_token_ms_10: int,
    slow_over_20s_count_10: int,
    latest_first_token_ms: int,
    usage_count_1d: int,
    actual_cost_1d: float,
    actual_cost_7d: float,
    speed_score: float,
    stability_score: float,
    capacity_score: float,
    cost_score: float,
    priority_score: float,
    maturity_score: float,
    dispatch_score: float,
    dispatch_weight: float,
    is_dispatch_eligible: bool,
    dispatch_block_reason: str | None,
    capacity_status: str,
    now: datetime,
) -> PoolAccountMetricSnapshot:
    return PoolAccountMetricSnapshot(
        pool_account_snapshot_id=snapshot_id,
        avg_first_token_ms_10=avg_first_token_ms_10,
        max_first_token_ms_10=max_first_token_ms_10,
        slow_over_20s_count_10=slow_over_20s_count_10,
        latest_first_token_ms=latest_first_token_ms,
        latest_used_at=now,
        recent_first_token_values_json=[latest_first_token_ms, avg_first_token_ms_10],
        usage_count_1d=usage_count_1d,
        actual_cost_1d=actual_cost_1d,
        actual_cost_7d=actual_cost_7d,
        speed_score=speed_score,
        stability_score=stability_score,
        capacity_score=capacity_score,
        cost_score=cost_score,
        priority_score=priority_score,
        maturity_score=maturity_score,
        dispatch_score=dispatch_score,
        dispatch_weight=dispatch_weight,
        is_dispatch_eligible=is_dispatch_eligible,
        dispatch_block_reason=dispatch_block_reason,
        capacity_status=capacity_status,
        circuit_status="open",
        captured_at=now,
    )


def test_pool_source_routes_return_default_policy() -> None:
    client, _ = create_client()
    headers = auth_headers(client)

    payload = {
        "name": "Weighted Pool",
        "platform": "sub2api_db",
        "host": "127.0.0.1",
        "port": 5432,
        "dbname": "sub2api",
        "username": "postgres",
        "password": "secret",
        "sslmode": "disable",
        "connect_timeout_seconds": 12,
        "is_enabled": True,
        "default_policy": {
            "recover_after_minutes": 18,
            "speed_weight": 36,
            "stability_weight": 22,
            "capacity_weight": 18,
            "cost_weight": 9,
            "priority_weight": 10,
            "maturity_weight": 5,
            "manual_weight_bias": 1.35,
            "is_weight_override_enabled": False,
        },
    }

    create_response = client.post(f"{settings.api_prefix}/pool/sources", headers=headers, json=payload)
    list_response = client.get(f"{settings.api_prefix}/pool/sources", headers=headers)

    assert create_response.status_code == 201
    created = create_response.json()
    assert created["name"] == "Weighted Pool"
    assert created["default_policy"]["recover_after_minutes"] == 18
    assert created["default_policy"]["speed_weight"] == pytest.approx(36.0)
    assert created["default_policy"]["manual_weight_bias"] == pytest.approx(1.35)
    assert created["default_policy"]["pool_db_source_id"] == created["id"]

    assert list_response.status_code == 200
    listed = list_response.json()
    assert len(listed) == 1
    assert listed[0]["default_policy"]["capacity_weight"] == pytest.approx(18.0)
    assert listed[0]["default_policy"]["is_weight_override_enabled"] is False
    app.dependency_overrides.clear()


def test_pool_dashboard_and_account_list_include_dispatch_fields_and_sorting() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        source = create_pool_source()
        db.add(source)
        db.flush()
        db.add(add_source_policy(source_id=source.id, manual_weight_bias=1.2))
        db.add_all(
            [
                add_account_snapshot(
                    snapshot_id=1,
                    source_id=source.id,
                    remote_account_id=101,
                    name="Claude-Fast",
                    platform="claude",
                    schedulable=True,
                    rate_multiplier=1.1,
                    priority=90,
                    concurrency=8,
                    load_factor=12,
                    groups=["claude", "vip"],
                    now=now,
                ),
                add_account_snapshot(
                    snapshot_id=2,
                    source_id=source.id,
                    remote_account_id=102,
                    name="GPT-Blocked",
                    platform="openai",
                    schedulable=False,
                    rate_multiplier=1.8,
                    priority=40,
                    concurrency=2,
                    load_factor=55,
                    groups=["gpt"],
                    now=now,
                ),
                add_account_snapshot(
                    snapshot_id=3,
                    source_id=source.id,
                    remote_account_id=103,
                    name="Gemini-Warn",
                    platform="gemini",
                    schedulable=True,
                    rate_multiplier=1.4,
                    priority=70,
                    concurrency=4,
                    load_factor=35,
                    groups=["gemini"],
                    now=now,
                ),
            ]
        )
        db.add_all(
            [
                add_metric_snapshot(
                    snapshot_id=1,
                    avg_first_token_ms_10=5200,
                    max_first_token_ms_10=9800,
                    slow_over_20s_count_10=0,
                    latest_first_token_ms=4900,
                    usage_count_1d=28,
                    actual_cost_1d=13.2,
                    actual_cost_7d=88.6,
                    speed_score=88.4,
                    stability_score=96.0,
                    capacity_score=84.0,
                    cost_score=80.0,
                    priority_score=90.0,
                    maturity_score=80.0,
                    dispatch_score=86.5,
                    dispatch_weight=103.8,
                    is_dispatch_eligible=True,
                    dispatch_block_reason=None,
                    capacity_status="healthy",
                    now=now,
                ),
                add_metric_snapshot(
                    snapshot_id=2,
                    avg_first_token_ms_10=21500,
                    max_first_token_ms_10=54000,
                    slow_over_20s_count_10=5,
                    latest_first_token_ms=51000,
                    usage_count_1d=7,
                    actual_cost_1d=4.1,
                    actual_cost_7d=19.4,
                    speed_score=10.0,
                    stability_score=18.0,
                    capacity_score=30.0,
                    cost_score=30.0,
                    priority_score=40.0,
                    maturity_score=40.0,
                    dispatch_score=22.5,
                    dispatch_weight=0,
                    is_dispatch_eligible=False,
                    dispatch_block_reason="manual_disabled",
                    capacity_status="manual_disabled",
                    now=now,
                ),
                add_metric_snapshot(
                    snapshot_id=3,
                    avg_first_token_ms_10=14200,
                    max_first_token_ms_10=22000,
                    slow_over_20s_count_10=2,
                    latest_first_token_ms=18000,
                    usage_count_1d=14,
                    actual_cost_1d=9.8,
                    actual_cost_7d=41.3,
                    speed_score=54.0,
                    stability_score=45.0,
                    capacity_score=66.0,
                    cost_score=60.0,
                    priority_score=70.0,
                    maturity_score=60.0,
                    dispatch_score=59.4,
                    dispatch_weight=35.64,
                    is_dispatch_eligible=True,
                    dispatch_block_reason=None,
                    capacity_status="warning",
                    now=now,
                ),
            ]
        )
        db.commit()

    dashboard_response = client.get(f"{settings.api_prefix}/pool/dashboard/summary", headers=headers)
    list_response = client.get(
        f"{settings.api_prefix}/pool/accounts",
        headers=headers,
        params={"sort_by": "dispatch_weight", "sort_order": "desc", "page": 1, "page_size": 2},
    )

    assert dashboard_response.status_code == 200
    dashboard = dashboard_response.json()
    assert dashboard["total_sources"] == 1
    assert dashboard["healthy_sources"] == 1
    assert dashboard["total_accounts"] == 3
    assert dashboard["schedulable_accounts"] == 2
    assert dashboard["warning_accounts"] == 1
    assert dashboard["manual_disabled_accounts"] == 1

    assert list_response.status_code == 200
    payload = list_response.json()
    assert payload["total"] == 3
    assert payload["page"] == 1
    assert payload["page_size"] == 2
    assert payload["total_pages"] == 2
    assert payload["summary"] == {
        "total": 3,
        "schedulable": 2,
        "warning": 1,
        "circuit_open": 0,
        "manual_disabled": 1,
        "avg_first_token_ms": pytest.approx((5200 + 21500 + 14200) / 3),
        "slow_accounts": 2,
    }
    assert [item["name"] for item in payload["items"]] == ["Claude-Fast", "Gemini-Warn"]
    assert payload["items"][0]["source_name"] == "Pool Source A"
    assert payload["items"][0]["dispatch_score"] == pytest.approx(86.5)
    assert payload["items"][0]["dispatch_weight"] == pytest.approx(103.8)
    assert payload["items"][0]["is_dispatch_eligible"] is True
    assert payload["items"][0]["dispatch_block_reason"] is None
    assert payload["items"][1]["dispatch_score"] == pytest.approx(59.4)
    assert payload["items"][1]["dispatch_weight"] == pytest.approx(35.64)
    app.dependency_overrides.clear()


def test_pool_rankings_route_supports_speed_and_weight_sorting(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    now = datetime.now(timezone.utc)
    calls: list[tuple[int, tuple[int, ...], int]] = []

    with session_factory() as db:
        source = create_pool_source()
        db.add(source)
        db.flush()
        db.add(add_source_policy(source_id=source.id))
        db.add_all(
            [
                add_account_snapshot(
                    snapshot_id=1,
                    source_id=source.id,
                    remote_account_id=201,
                    name="Alpha",
                    platform="claude",
                    schedulable=True,
                    rate_multiplier=1.1,
                    priority=80,
                    concurrency=6,
                    load_factor=12,
                    groups=["claude"],
                    now=now,
                ),
                add_account_snapshot(
                    snapshot_id=2,
                    source_id=source.id,
                    remote_account_id=202,
                    name="Beta",
                    platform="openai",
                    schedulable=True,
                    rate_multiplier=1.3,
                    priority=60,
                    concurrency=5,
                    load_factor=25,
                    groups=["gpt"],
                    now=now,
                ),
                add_account_snapshot(
                    snapshot_id=3,
                    source_id=source.id,
                    remote_account_id=203,
                    name="Gamma",
                    platform="gemini",
                    schedulable=False,
                    rate_multiplier=1.7,
                    priority=40,
                    concurrency=3,
                    load_factor=60,
                    groups=["gemini"],
                    now=now,
                ),
            ]
        )
        db.add_all(
            [
                add_metric_snapshot(
                    snapshot_id=1,
                    avg_first_token_ms_10=9000,
                    max_first_token_ms_10=12000,
                    slow_over_20s_count_10=0,
                    latest_first_token_ms=8200,
                    usage_count_1d=20,
                    actual_cost_1d=8.2,
                    actual_cost_7d=55.1,
                    speed_score=72.0,
                    stability_score=95.0,
                    capacity_score=78.0,
                    cost_score=80.0,
                    priority_score=80.0,
                    maturity_score=80.0,
                    dispatch_score=77.5,
                    dispatch_weight=77.5,
                    is_dispatch_eligible=True,
                    dispatch_block_reason=None,
                    capacity_status="healthy",
                    now=now,
                ),
                add_metric_snapshot(
                    snapshot_id=2,
                    avg_first_token_ms_10=11000,
                    max_first_token_ms_10=18000,
                    slow_over_20s_count_10=1,
                    latest_first_token_ms=10400,
                    usage_count_1d=18,
                    actual_cost_1d=6.6,
                    actual_cost_7d=40.0,
                    speed_score=63.0,
                    stability_score=80.0,
                    capacity_score=74.0,
                    cost_score=60.0,
                    priority_score=60.0,
                    maturity_score=60.0,
                    dispatch_score=64.0,
                    dispatch_weight=64.0,
                    is_dispatch_eligible=True,
                    dispatch_block_reason=None,
                    capacity_status="healthy",
                    now=now,
                ),
                add_metric_snapshot(
                    snapshot_id=3,
                    avg_first_token_ms_10=13000,
                    max_first_token_ms_10=24000,
                    slow_over_20s_count_10=3,
                    latest_first_token_ms=22000,
                    usage_count_1d=8,
                    actual_cost_1d=3.1,
                    actual_cost_7d=20.5,
                    speed_score=44.0,
                    stability_score=30.0,
                    capacity_score=52.0,
                    cost_score=30.0,
                    priority_score=40.0,
                    maturity_score=40.0,
                    dispatch_score=64.0,
                    dispatch_weight=64.0,
                    is_dispatch_eligible=False,
                    dispatch_block_reason="manual_disabled",
                    capacity_status="manual_disabled",
                    now=now,
                ),
            ]
        )
        db.commit()

    def fake_window_stats(source, remote_account_ids, window_hours):
        calls.append((source.id, tuple(remote_account_ids), window_hours))
        return {
            201: {
                "avg_first_token_ms_10": 8000,
                "max_first_token_ms_10": 11000,
                "slow_over_20s_count_10": 0,
                "latest_first_token_ms": 7800,
                "latest_used_at": now,
                "recent_first_token_values": [7800, 8200, 8000],
            },
            202: {
                "avg_first_token_ms_10": 5000,
                "max_first_token_ms_10": 9000,
                "slow_over_20s_count_10": 0,
                "latest_first_token_ms": 5200,
                "latest_used_at": now,
                "recent_first_token_values": [5200, 4800, 5000],
            },
            203: {
                "avg_first_token_ms_10": 15000,
                "max_first_token_ms_10": 26000,
                "slow_over_20s_count_10": 3,
                "latest_first_token_ms": 24000,
                "latest_used_at": now,
                "recent_first_token_values": [24000, 18000, 15000],
            },
        }

    monkeypatch.setattr(pool_routes, "_load_first_token_window_stats", fake_window_stats)

    speed_response = client.get(
        f"{settings.api_prefix}/pool/rankings/first-token",
        headers=headers,
        params={"sort_mode": "speed", "sort_order": "asc", "window_hours": 6},
    )
    weight_response = client.get(
        f"{settings.api_prefix}/pool/rankings/first-token",
        headers=headers,
        params={"sort_mode": "weight", "sort_order": "desc", "window_hours": 1},
    )

    assert speed_response.status_code == 200
    speed_payload = speed_response.json()
    assert [item["account_name"] for item in speed_payload] == ["Beta", "Alpha", "Gamma"]
    assert speed_payload[0]["avg_first_token_ms_10"] == pytest.approx(5000.0)
    assert speed_payload[0]["recent_first_token_values"] == [5200, 4800, 5000]
    assert speed_payload[2]["dispatch_block_reason"] == "manual_disabled"
    assert speed_payload[2]["is_dispatch_eligible"] is False

    assert weight_response.status_code == 200
    weight_payload = weight_response.json()
    assert [item["account_name"] for item in weight_payload] == ["Alpha", "Beta", "Gamma"]
    assert weight_payload[0]["dispatch_score"] == pytest.approx(77.5)
    assert weight_payload[0]["dispatch_weight"] == pytest.approx(77.5)
    assert weight_payload[1]["dispatch_score"] == pytest.approx(64.0)
    assert weight_payload[1]["dispatch_weight"] == pytest.approx(64.0)
    assert weight_payload[0]["groups"] == ["claude"]
    assert weight_payload[0]["source_name"] == "Pool Source A"

    assert calls == [
        (1, (201, 202, 203), 6),
        (1, (201, 202, 203), 1),
    ]
    app.dependency_overrides.clear()


def test_pool_events_route_returns_joined_source_and_account_name() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    now = datetime.now(timezone.utc)

    with session_factory() as db:
        source = create_pool_source(name="Pool Source A")
        account = add_account_snapshot(
            snapshot_id=1,
            source_id=1,
            remote_account_id=101,
            name="GPT-Worker",
            platform="openai",
            schedulable=False,
            rate_multiplier=1.0,
            priority=30,
            concurrency=2,
            load_factor=5,
            groups=["gpt"],
            now=now,
        )
        event = PoolDispatchEvent(
            pool_db_source_id=1,
            pool_account_snapshot_id=1,
            event_type="auto_circuit",
            status="success",
            actor="system",
            reason="managed-by-sub2api-admin:auto-circuit:first_token_ms>=50000",
            before_value_json={"schedulable": True},
            after_value_json={"schedulable": False},
            payload_json={"latest_first_token_ms": 56000},
            happened_at=now,
        )
        db.add_all([source, account, event])
        db.commit()

    response = client.get(f"{settings.api_prefix}/pool/events", headers=headers)
    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["source_name"] == "Pool Source A"
    assert payload[0]["account_name"] == "GPT-Worker"
    app.dependency_overrides.clear()
