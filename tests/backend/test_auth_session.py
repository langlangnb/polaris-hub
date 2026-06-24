import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from app.models.data_source import DataSource, SourceCredential
from app.services.auth.newapi import NewApiAuthProvider
from app.services.auth_session import AuthSessionProvider
from app.services.credentials import CredentialCipher


def build_source(
    *,
    platform: str = "sub2api",
    username: str = "user@example.com",
    password: str = "secret",
    auth_state: dict | None = None,
) -> DataSource:
    source = DataSource(
        id=1,
        name="source",
        source_kind="upstream_rate",
        platform=platform,
        base_url="https://example.com",
        timezone="Asia/Shanghai",
        is_enabled=True,
        health_status="healthy",
    )
    source.credential = SourceCredential(
        username=username,
        password_encrypted=CredentialCipher.encrypt(password),
        auth_mode="bearer" if platform == "sub2api" else "cookie_header",
        auth_state_json=auth_state or {},
        auth_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    return source


def test_is_auth_state_usable_for_sub2api_and_newapi() -> None:
    provider = AuthSessionProvider()

    sub2api_source = build_source(platform="sub2api")
    newapi_source = build_source(platform="newapi")

    assert provider.is_auth_state_usable(sub2api_source, {"access_token": "token"}) is True
    assert provider.is_auth_state_usable(sub2api_source, {"access_token": ""}) is False
    assert provider.is_auth_state_usable(newapi_source, {"cookies": {"session": "abc"}}) is True
    assert provider.is_auth_state_usable(newapi_source, {"headers": {"New-Api-User": "1"}}) is False


def test_can_auto_login_rejects_manual_token_mode() -> None:
    provider = AuthSessionProvider()

    manual_source = build_source(
        platform="sub2api",
        username="__manual__",
        password="__manual__",
        auth_state={"access_token": "manual-token"},
    )
    normal_source = build_source(platform="newapi", username="langlang", password="Langlang66")

    assert provider.can_auto_login(manual_source) is False
    assert provider.can_auto_login(normal_source) is True


def test_ensure_auth_state_uses_existing_token_without_refresh(monkeypatch) -> None:
    provider = AuthSessionProvider()
    called = False

    async def fake_refresh_auth_state(db, data_source) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(provider, "refresh_auth_state", fake_refresh_auth_state)

    data_source = build_source(platform="sub2api", auth_state={"access_token": "cached-token"})
    auth_state = asyncio.run(provider.ensure_auth_state(None, data_source))

    assert auth_state == {"access_token": "cached-token"}
    assert called is False


def test_ensure_auth_state_accepts_naive_expiry_from_sqlite(monkeypatch) -> None:
    provider = AuthSessionProvider()
    called = False

    async def fake_refresh_auth_state(db, data_source) -> None:
        nonlocal called
        called = True

    monkeypatch.setattr(provider, "refresh_auth_state", fake_refresh_auth_state)

    data_source = build_source(platform="sub2api", auth_state={"access_token": "cached-token"})
    data_source.credential.auth_expires_at = datetime.utcnow() + timedelta(hours=1)

    auth_state = asyncio.run(provider.ensure_auth_state(None, data_source))

    assert auth_state == {"access_token": "cached-token"}
    assert called is False


def test_ensure_auth_state_refreshes_when_auth_state_missing(monkeypatch) -> None:
    provider = AuthSessionProvider()
    data_source = build_source(platform="newapi", auth_state={})

    async def fake_refresh_if_still_current(db, source, previous_auth_state):  # noqa: ANN001
        source.credential.auth_state_json = {"cookies": {"session": "fresh"}}
        return source.credential.auth_state_json

    monkeypatch.setattr(provider, "refresh_auth_state_if_still_current", fake_refresh_if_still_current)

    auth_state = asyncio.run(provider.ensure_auth_state(object(), data_source))

    assert auth_state == {"cookies": {"session": "fresh"}}


def test_is_auth_expired_response_matches_401() -> None:
    provider = AuthSessionProvider()
    data_source = build_source(platform="sub2api")
    request = httpx.Request("GET", "https://example.com/api")
    response = httpx.Response(401, request=request, json={"message": "unauthorized"})

    assert provider.is_auth_expired_response(data_source, response=response) is True


def test_is_auth_expired_response_matches_invalid_token_message() -> None:
    provider = AuthSessionProvider()
    data_source = build_source(platform="sub2api")
    request = httpx.Request("GET", "https://example.com/api")
    response = httpx.Response(200, request=request, json={"message": "token 已失效"})

    assert provider.is_auth_expired_response(data_source, response=response) is True


def test_is_auth_expired_response_does_not_misclassify_common_business_token_text() -> None:
    provider = AuthSessionProvider()
    data_source = build_source(platform="sub2api")
    request = httpx.Request("GET", "https://example.com/api")
    response = httpx.Response(400, request=request, json={"message": "token quota is insufficient"})

    assert provider.is_auth_expired_response(data_source, response=response) is False


def test_is_auth_expired_response_does_not_misclassify_newapi_ratio_error() -> None:
    provider = AuthSessionProvider()
    data_source = build_source(platform="newapi")
    request = httpx.Request("GET", "https://example.com/api")
    response = httpx.Response(400, request=request, json={"message": "group ratio invalid"})

    assert provider.is_auth_expired_response(data_source, response=response) is False


def test_request_with_auto_refresh_retries_when_body_reports_expired(monkeypatch) -> None:
    provider = AuthSessionProvider()
    source = build_source(platform="sub2api", auth_state={"access_token": "old-token"})

    class FakeClient:
        def __init__(self) -> None:
            self.calls = 0

        async def request(self, method, url, headers=None, cookies=None, params=None, json=None):  # noqa: ANN001
            self.calls += 1
            request = httpx.Request(method, url, headers=headers or {})
            if self.calls == 1:
                return httpx.Response(200, request=request, json={"message": "token 已失效"})
            return httpx.Response(200, request=request, json={"data": {"ok": True}})

    async def fake_refresh_if_still_current(db, data_source, previous_auth_state):  # noqa: ANN001
        data_source.credential.auth_state_json = {"access_token": "new-token"}
        return data_source.credential.auth_state_json

    monkeypatch.setattr(provider, "refresh_auth_state_if_still_current", fake_refresh_if_still_current)

    response, auth_state = asyncio.run(
        provider.request_with_auto_refresh(
            object(),
            source,
            FakeClient(),
            "GET",
            "https://example.com/api",
            {"access_token": "old-token"},
        )
    )

    assert response.json() == {"data": {"ok": True}}
    assert auth_state == {"access_token": "new-token"}


def test_newapi_provider_extracts_session_and_user_id_from_headers_and_payload() -> None:
    provider = NewApiAuthProvider()
    request = httpx.Request("POST", "https://example.com/api/user/login")
    response = httpx.Response(
        200,
        request=request,
        headers={"set-cookie": "session=session-from-header; Path=/; HttpOnly"},
        json={"data": {"user": {"id": 194}}},
    )

    session_value = provider._extract_session_cookie(response, response.json())
    user_id = provider._extract_user_id(response.json(), {"username": "langlang"})

    assert session_value == "session-from-header"
    assert user_id == "194"
