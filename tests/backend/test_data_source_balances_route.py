from datetime import datetime, timedelta, timezone

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.base import Base
from app.models.data_source import DataSource, SourceCredential
from app.services.credentials import CredentialCipher
from app.services.source_balance import SourceBalanceResult, source_balance_service


def create_client() -> tuple[TestClient, sessionmaker]:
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


def test_balance_route_returns_statuses_and_auto_login_fetch(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()

    with session_factory() as db:
        ready_source = DataSource(
            id=1,
            name="ready",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        ready_source.credential = SourceCredential(
            username="user1",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token1"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        disabled_source = DataSource(
            id=2,
            name="disabled",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=False,
            health_status="healthy",
        )
        disabled_source.credential = SourceCredential(
            username="user2",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token2"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        auto_login_source = DataSource(
            id=3,
            name="auto-login",
            source_kind="upstream_rate",
            platform="newapi",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        auto_login_source.credential = SourceCredential(
            username="langlang",
            password_encrypted=CredentialCipher.encrypt("Langlang66"),
            auth_mode="cookie_header",
            auth_state_json={},
            auth_expires_at=None,
        )
        manual_source = DataSource(
            id=4,
            name="manual-needs-login",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        manual_source.credential = SourceCredential(
            username="__manual__",
            password_encrypted=CredentialCipher.encrypt("__manual__"),
            auth_mode="bearer",
            auth_state_json={},
            auth_expires_at=None,
        )
        db.add_all([ready_source, disabled_source, auto_login_source, manual_source])
        db.commit()

    calls: list[tuple[int, dict]] = []

    async def fake_fetch_balance_with_auth_state(db, source, auth_state, client=None, allow_cached=True):  # noqa: ANN001
        calls.append((source.id, auth_state))
        return SourceBalanceResult(
            amount=12.5 + source.id,
            unit="balance",
            raw_value=12.5 + source.id,
            raw_field="data.balance",
        )

    monkeypatch.setattr(source_balance_service, "fetch_balance_with_auth_state", fake_fetch_balance_with_auth_state)

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [1, 2, 3, 4, 999]},
    )

    assert response.status_code == 200
    rows = response.json()
    assert [row["data_source_id"] for row in rows] == [1, 2, 3, 4, 999]
    assert rows[0]["status"] == "ok"
    assert rows[1]["status"] == "disabled"
    assert rows[2]["status"] == "ok"
    assert rows[3]["status"] == "needs_login"
    assert rows[4]["status"] == "not_found"
    assert calls == [(1, {"access_token": "token1"}), (3, {})]

    app.dependency_overrides.clear()


def test_list_sources_returns_persisted_balance_cache() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()

    with session_factory() as db:
        source = DataSource(
            id=10,
            name="persisted-cache",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
            cached_balance_amount=8.88,
            cached_balance_unit="balance",
            cached_balance_raw=8.88,
            cached_balance_updated_at=datetime.now(timezone.utc) - timedelta(minutes=30),
        )
        source.credential = SourceCredential(
            username="user10",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token10"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(source)
        db.commit()

    response = client.get(f"{settings.api_prefix}/data-sources", headers=headers)

    assert response.status_code == 200
    row = next(item for item in response.json() if item["id"] == 10)
    assert row["realtime_balance"] == 8.88
    assert row["cached"] is True
    assert row["status"] == "ok"
    assert row["stale"] is True

    app.dependency_overrides.clear()


def test_balance_route_clears_last_error_after_success(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()

    with session_factory() as db:
        ready_source = DataSource(
            id=6,
            name="recover",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="error",
            last_error="old error",
        )
        ready_source.credential = SourceCredential(
            username="user6",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token6"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(ready_source)
        db.commit()

    async def fake_fetch_balance_with_auth_state(db, source, auth_state, client=None, allow_cached=True):  # noqa: ANN001
        return SourceBalanceResult(amount=6.6, unit="balance", raw_value=6.6, raw_field="data.balance")

    monkeypatch.setattr(source_balance_service, "fetch_balance_with_auth_state", fake_fetch_balance_with_auth_state)

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [6]},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["status"] == "ok"

    with session_factory() as db:
        refreshed = db.get(DataSource, 6)
        assert refreshed is not None
        assert refreshed.health_status == "healthy"
        assert refreshed.last_error is None

    app.dependency_overrides.clear()


def test_balance_route_returns_stale_cache_on_failure(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()
    source_balance_service.set_cached_balance(
        5,
        SourceBalanceResult(amount=9.9, unit="balance", raw_value=9.9, raw_field="data.balance"),
    )
    stale_cached_at, stale_cached_result = source_balance_service.cache[5]
    source_balance_service.cache[5] = (
        stale_cached_at - source_balance_service.cache_ttl - timedelta(seconds=1),
        stale_cached_result,
    )

    with session_factory() as db:
        stale_source = DataSource(
            id=5,
            name="stale",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        stale_source.credential = SourceCredential(
            username="user5",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token5"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(stale_source)
        db.commit()

    async def fake_fetch_balance_with_auth_state(db, source, auth_state, client=None, allow_cached=True):  # noqa: ANN001
        raise RuntimeError("boom")

    monkeypatch.setattr(source_balance_service, "fetch_balance_with_auth_state", fake_fetch_balance_with_auth_state)

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [5]},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["status"] == "stale"
    assert row["cached"] is True
    assert row["stale"] is True
    assert row["realtime_balance"] == 9.9
    assert row["message"]
    assert row["health_status"] == "error"
    assert row["last_error"]

    with session_factory() as db:
        failed = db.get(DataSource, 5)
        assert failed is not None
        assert failed.health_status == "error"
        assert failed.last_error is not None

    app.dependency_overrides.clear()


def test_balance_route_falls_back_to_persisted_database_cache_on_failure(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()

    with session_factory() as db:
        source = DataSource(
            id=11,
            name="db-cache-fallback",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
            cached_balance_amount=7.77,
            cached_balance_unit="balance",
            cached_balance_raw=7.77,
            cached_balance_updated_at=datetime.now(timezone.utc) - timedelta(hours=1),
        )
        source.credential = SourceCredential(
            username="user11",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token11"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(source)
        db.commit()

    async def fake_fetch_balance_with_auth_state(db, source, auth_state, client=None, allow_cached=True):  # noqa: ANN001
        raise RuntimeError("boom")

    monkeypatch.setattr(source_balance_service, "fetch_balance_with_auth_state", fake_fetch_balance_with_auth_state)

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [11]},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["status"] == "stale"
    assert row["cached"] is True
    assert row["stale"] is True
    assert row["realtime_balance"] == 7.77

    app.dependency_overrides.clear()


def test_balance_route_persists_latest_balance_snapshot_on_success(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()

    with session_factory() as db:
        source = DataSource(
            id=12,
            name="persist-success",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        source.credential = SourceCredential(
            username="user12",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token12"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(source)
        db.commit()

    async def fake_fetch_balance_with_auth_state(db, source, auth_state, client=None, allow_cached=True):  # noqa: ANN001
        return SourceBalanceResult(amount=12.34, unit="balance", raw_value=12.34, raw_field="data.balance")

    monkeypatch.setattr(source_balance_service, "fetch_balance_with_auth_state", fake_fetch_balance_with_auth_state)

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [12]},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["status"] == "ok"
    assert row["realtime_balance"] == 12.34

    with session_factory() as db:
        refreshed = db.get(DataSource, 12)
        assert refreshed is not None
        assert float(refreshed.cached_balance_amount) == 12.34
        assert refreshed.cached_balance_unit == "balance"
        assert float(refreshed.cached_balance_raw) == 12.34
        assert refreshed.cached_balance_updated_at is not None

    app.dependency_overrides.clear()


def test_balance_route_returns_detailed_timeout_reason(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()

    with session_factory() as db:
        timeout_source = DataSource(
            id=7,
            name="timeout-source",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        timeout_source.credential = SourceCredential(
            username="user7",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token7"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(timeout_source)
        db.commit()

    async def fake_fetch_balance_with_auth_state(db, source, auth_state, client=None, allow_cached=True):  # noqa: ANN001
        request = httpx.Request("GET", "https://example.com/api/v1/auth/me")
        raise httpx.ReadTimeout("timed out while reading response", request=request)

    monkeypatch.setattr(source_balance_service, "fetch_balance_with_auth_state", fake_fetch_balance_with_auth_state)

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [7]},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["status"] == "timeout"
    assert row["message"]
    assert row["last_error"]

    with session_factory() as db:
        timeout_row = db.get(DataSource, 7)
        assert timeout_row is not None
        assert timeout_row.last_error is not None

    app.dependency_overrides.clear()


def test_balance_route_returns_needs_refresh_for_invalid_manual_auth_state() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()

    with session_factory() as db:
        manual_source = DataSource(
            id=8,
            name="manual-invalid",
            source_kind="upstream_rate",
            platform="newapi",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        manual_source.credential = SourceCredential(
            username="__manual__",
            password_encrypted=CredentialCipher.encrypt("__manual__"),
            auth_mode="cookie_header",
            auth_state_json={"headers": {"New-Api-User": "194"}},
            auth_expires_at=None,
        )
        db.add(manual_source)
        db.commit()

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [8]},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["status"] == "needs_refresh"
    assert row["message"]

    app.dependency_overrides.clear()


def test_balance_route_force_refresh_bypasses_short_cache(monkeypatch) -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)
    source_balance_service.cache.clear()
    source_balance_service.set_cached_balance(
        9,
        SourceBalanceResult(amount=1.1, unit="balance", raw_value=1.1, raw_field="data.balance"),
    )

    with session_factory() as db:
        source = DataSource(
            id=9,
            name="force-refresh",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        source.credential = SourceCredential(
            username="user9",
            password_encrypted=CredentialCipher.encrypt("secret"),
            auth_mode="bearer",
            auth_state_json={"access_token": "token9"},
            auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(source)
        db.commit()

    async def fake_fetch_balance_with_auth_state(
        db,  # noqa: ANN001
        source,  # noqa: ANN001
        auth_state,  # noqa: ANN001
        client=None,  # noqa: ANN001
        allow_cached=True,  # noqa: ANN001
    ):
        assert allow_cached is False
        return SourceBalanceResult(amount=9.9, unit="balance", raw_value=9.9, raw_field="data.balance")

    monkeypatch.setattr(source_balance_service, "fetch_balance_with_auth_state", fake_fetch_balance_with_auth_state)

    response = client.post(
        f"{settings.api_prefix}/data-sources/balances",
        headers=headers,
        json={"source_ids": [9], "force_refresh": True},
    )

    assert response.status_code == 200
    row = response.json()[0]
    assert row["status"] == "ok"
    assert row["realtime_balance"] == 9.9

    app.dependency_overrides.clear()
