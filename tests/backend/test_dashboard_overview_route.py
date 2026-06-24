from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.alert import AlertEvent, AlertRule
from app.models.base import Base
from app.models.customer import Customer
from app.models.data_source import DataSource, SourceCredential
from app.models.pool import PoolAccountMetricSnapshot, PoolAccountSnapshot, PoolDbSource
from app.services.credentials import CredentialCipher


def create_client():
    engine = create_engine(
        "sqlite://",
        future=True,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    return client, TestingSessionLocal


def auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        f"{settings.api_prefix}/auth/login",
        json={"username": settings.admin_username, "password": settings.admin_password},
    )
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_dashboard_overview_route_returns_summary() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)

    with session_factory() as db:
        healthy_source = DataSource(
            id=1,
            name="自有站",
            source_kind="own_customer",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        healthy_source.credential = SourceCredential(
            username="admin",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token-1"},
        )
        error_source = DataSource(
            id=2,
            name="上游站",
            source_kind="upstream_rate",
            platform="newapi",
            base_url="https://example.org",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="error",
        )
        error_source.credential = SourceCredential(
            username="user",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="cookie_header",
            auth_state_json={"cookies": {"session": "session-1"}},
        )
        db.add_all(
            [
                healthy_source,
                error_source,
                Customer(
                    id=1,
                    data_source_id=1,
                    external_user_id=1001,
                    email="a@example.com",
                    username="a",
                    role="user",
                    status="active",
                    balance=5,
                    total_recharged=50,
                    concurrency_limit=1,
                    current_concurrency=0,
                    allowed_groups_json=["gpt"],
                    raw_payload_json={},
                ),
                Customer(
                    id=2,
                    data_source_id=1,
                    external_user_id=1002,
                    email="b@example.com",
                    username="b",
                    role="user",
                    status="active",
                    balance=0,
                    total_recharged=30,
                    concurrency_limit=1,
                    current_concurrency=0,
                    allowed_groups_json=["claude"],
                    raw_payload_json={},
                ),
                AlertRule(
                    id=1,
                    name="低余额提醒",
                    target_scope_json={},
                    trigger_type="fixed_threshold",
                    severity="high",
                    config_json={},
                    cooldown_minutes=30,
                    channel_json={},
                    is_enabled=True,
                ),
                AlertEvent(
                    id=1,
                    alert_rule_id=1,
                    entity_type="customer",
                    entity_key="b@example.com",
                    dedupe_key="alert-1",
                    severity="high",
                    title="余额不足",
                    message="客户余额不足",
                    payload_json={},
                    status="new",
                    triggered_at=datetime.now(timezone.utc),
                ),
                PoolDbSource(
                    id=1,
                    name="号池",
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
                ),
                PoolAccountSnapshot(
                    id=1,
                    pool_db_source_id=1,
                    remote_account_id=99,
                    name="worker",
                    platform="claude",
                    type="cookie",
                    status="active",
                    schedulable=True,
                    rate_multiplier=1,
                    priority=10,
                    concurrency=2,
                    raw_payload_json={},
                    synced_at=datetime.now(timezone.utc),
                ),
                PoolAccountMetricSnapshot(
                    pool_account_snapshot_id=1,
                    avg_first_token_ms_10=15000,
                    max_first_token_ms_10=25000,
                    slow_over_20s_count_10=2,
                    latest_first_token_ms=22000,
                    usage_count_1d=5,
                    actual_cost_1d=10,
                    actual_cost_7d=30,
                    capacity_status="tight",
                    circuit_status="open",
                    captured_at=datetime.now(timezone.utc),
                ),
            ]
        )
        db.commit()

    response = client.get(f"{settings.api_prefix}/dashboard/overview", headers=headers)

    assert response.status_code == 200
    assert response.json() == {
        "total_customers": 2,
        "active_alerts": 1,
        "low_balance_customers": 1,
        "data_sources_total": 2,
        "data_sources_error": 1,
        "pool_sources_total": 1,
        "pool_accounts_total": 1,
        "pool_accounts_warning": 1,
    }
    app.dependency_overrides.clear()
