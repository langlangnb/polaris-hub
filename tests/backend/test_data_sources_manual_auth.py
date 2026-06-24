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


def test_create_data_source_with_manual_sub2api_token() -> None:
    client, _session_factory = create_client()
    headers = auth_headers(client)

    response = client.post(
        f"{settings.api_prefix}/data-sources",
        headers=headers,
        json={
            "name": "sub2api manual",
            "source_kind": "upstream_rate",
            "platform": "sub2api",
            "base_url": "https://example.com",
            "auth_input_mode": "manual_token",
            "manual_access_token": "manual-token-value",
            "timezone": "Asia/Shanghai",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["auth_input_mode"] == "manual_token"
    assert body["manual_auth_configured"] is True
    assert body["auth_mode"] == "bearer"
    assert body["username"] == "__manual__"
    app.dependency_overrides.clear()


def test_create_data_source_with_manual_newapi_session() -> None:
    client, _session_factory = create_client()
    headers = auth_headers(client)

    response = client.post(
        f"{settings.api_prefix}/data-sources",
        headers=headers,
        json={
            "name": "newapi manual",
            "source_kind": "upstream_rate",
            "platform": "newapi",
            "base_url": "https://example.com",
            "auth_input_mode": "manual_token",
            "manual_session_cookie": "session-cookie-value",
            "manual_new_api_user": "194",
            "timezone": "Asia/Shanghai",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["auth_input_mode"] == "manual_token"
    assert body["manual_auth_configured"] is True
    assert body["auth_mode"] == "cookie_header"
    app.dependency_overrides.clear()


def test_update_manual_data_source_preserves_token_when_not_reentered() -> None:
    client, session_factory = create_client()
    headers = auth_headers(client)

    with session_factory() as db:
        source = DataSource(
            id=8,
            name="manual-old",
            source_kind="upstream_rate",
            platform="sub2api",
            base_url="https://example.com",
            timezone="Asia/Shanghai",
            is_enabled=True,
            health_status="healthy",
        )
        source.credential = SourceCredential(
            username="__manual__",
            password_encrypted=CredentialCipher.encrypt("__manual__"),
            auth_mode="bearer",
            auth_state_json={"access_token": "keep-me"},
        )
        db.add(source)
        db.commit()

    response = client.put(
        f"{settings.api_prefix}/data-sources/8",
        headers=headers,
        json={
            "name": "manual-new",
            "auth_input_mode": "manual_token",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "manual-new"
    assert body["auth_input_mode"] == "manual_token"

    with session_factory() as db:
        refreshed = db.get(DataSource, 8)
        assert refreshed is not None
        assert refreshed.credential is not None
        assert refreshed.credential.auth_state_json["access_token"] == "keep-me"

    app.dependency_overrides.clear()
