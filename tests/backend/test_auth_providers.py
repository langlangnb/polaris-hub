import asyncio

import httpx
import pytest

from app.services.auth.newapi import NewApiAuthProvider
from app.services.auth.base import AuthProviderError
from app.services.auth.sub2api import Sub2ApiAuthProvider


def test_sub2api_auth_login_payload_uses_account_for_auth_login() -> None:
    provider = Sub2ApiAuthProvider()

    payload = provider._build_payload("/auth/login", "demo@example.com", "secret", None)

    assert payload == {"account": "demo@example.com", "password": "secret"}


def test_sub2api_auth_login_payload_uses_email_for_legacy_api() -> None:
    provider = Sub2ApiAuthProvider()

    payload = provider._build_payload("/api/v1/auths/signin", "demo@example.com", "secret", None)

    assert payload == {"email": "demo@example.com", "password": "secret"}


def test_newapi_prepare_request_puts_turnstile_into_query() -> None:
    provider = NewApiAuthProvider()

    url, payload = provider._prepare_request(
        "https://example.com/api/user/login?turnstile=",
        "demo",
        "secret",
        {"turnstile": "abc123", "remember": True},
    )

    assert url == "https://example.com/api/user/login?turnstile=abc123"
    assert payload == {"username": "demo", "password": "secret", "remember": True}


def test_data_source_update_schema_accepts_extra_login_payload_json() -> None:
    from app.schemas.data_source import DataSourceUpdate

    payload = DataSourceUpdate(extra_login_payload_json={"turnstile": "", "code": "123456"})

    assert payload.extra_login_payload_json == {"turnstile": "", "code": "123456"}


def test_newapi_extract_session_from_nested_payload() -> None:
    provider = NewApiAuthProvider()
    request = httpx.Request("POST", "https://example.com/api/user/login")
    response = httpx.Response(
        200,
        request=request,
        json={"data": {"cookies": {"session": "session-from-json"}, "id": 194}},
    )

    session_value = provider._extract_session_cookie(response, response.json())
    user_id = provider._extract_user_id(response.json(), {"username": "langlang"})

    assert session_value == "session-from-json"
    assert user_id == "194"


def test_newapi_login_error_reports_missing_session_before_fallback_404(monkeypatch) -> None:
    provider = NewApiAuthProvider()

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
            self.calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
            return None

        async def post(self, url: str, json: dict | None = None) -> httpx.Response:
            self.calls += 1
            request = httpx.Request("POST", url, json=json)
            if self.calls == 1:
                return httpx.Response(
                    200,
                    request=request,
                    json={"success": True, "message": "login ok"},
                )
            return httpx.Response(
                404,
                request=request,
                json={"message": "Not Found"},
            )

    monkeypatch.setattr("app.services.auth.newapi.httpx.AsyncClient", FakeClient)

    with pytest.raises(AuthProviderError) as exc_info:
        asyncio.run(
            provider.login(
                "https://example.com",
                "langlang",
                "secret",
            )
        )

    error_text = str(exc_info.value)
    assert "/api/user/login?turnstile=" in error_text
    assert "missing session cookie" in error_text
    assert "/api/login: HTTP 404" in error_text
