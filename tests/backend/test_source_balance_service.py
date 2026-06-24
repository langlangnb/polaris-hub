import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from app.models.data_source import DataSource, SourceCredential
from app.services.credentials import CredentialCipher
from app.services.source_balance import SourceBalanceResult, SourceBalanceService


def build_source(
    *,
    source_id: int,
    platform: str,
    auth_state: dict | None = None,
) -> DataSource:
    source = DataSource(
        id=source_id,
        name=f"source-{source_id}",
        source_kind="upstream_rate" if platform == "newapi" else "own_customer",
        platform=platform,
        base_url="https://example.com",
        timezone="Asia/Shanghai",
        is_enabled=True,
        health_status="healthy",
    )
    source.credential = SourceCredential(
        username="admin" if platform == "sub2api" else "langlang",
        password_encrypted=CredentialCipher.encrypt("secret"),
        auth_mode="bearer" if platform == "sub2api" else "cookie_header",
        auth_state_json=auth_state or {},
    )
    return source


def test_get_stale_cached_balance_returns_expired_value() -> None:
    service = SourceBalanceService()
    result = SourceBalanceResult(amount=1.23, unit="balance", raw_value=1.23, raw_field="data.balance")
    service.set_cached_balance(1, result)

    cached = service.get_stale_cached_balance(1)

    assert cached == result


def test_get_display_cached_balance_reads_database_snapshot() -> None:
    service = SourceBalanceService()
    source = build_source(source_id=6, platform="sub2api")
    source.cached_balance_amount = 4.56
    source.cached_balance_unit = "balance"
    source.cached_balance_raw = 4.56
    source.cached_balance_updated_at = datetime.now(timezone.utc) - timedelta(hours=2)

    cached = service.get_display_cached_balance(source)

    assert cached is not None
    assert cached.amount == 4.56
    assert cached.unit == "balance"


def test_fetch_balance_with_auth_state_reuses_fresh_cache() -> None:
    service = SourceBalanceService()
    expected = SourceBalanceResult(amount=3.21, unit="balance", raw_value=3.21, raw_field="data.balance")
    service.set_cached_balance(1, expected)
    source = build_source(source_id=1, platform="sub2api")

    async def run() -> SourceBalanceResult:
        return await service.fetch_balance_with_auth_state(None, source, {"access_token": "cached-token"})

    result = asyncio.run(run())

    assert result == expected


def test_mark_balance_stale_forces_next_request_to_refetch(monkeypatch) -> None:
    service = SourceBalanceService()
    cached = SourceBalanceResult(amount=3.21, unit="balance", raw_value=3.21, raw_field="data.balance")
    service.set_cached_balance(1, cached)
    service.mark_balance_stale(1)
    source = build_source(
        source_id=1,
        platform="sub2api",
        auth_state={"access_token": "fresh-token"},
    )
    calls = 0

    class FakeClient:
        async def request(self, method, url, headers=None, cookies=None, params=None, json=None):  # noqa: ANN001
            nonlocal calls
            calls += 1
            request = httpx.Request(method, url, headers=headers or {})
            return httpx.Response(200, request=request, json={"data": {"balance": 7.77}})

    async def fake_request_with_auto_refresh(
        db,  # noqa: ANN001
        data_source,  # noqa: ANN001
        client,  # noqa: ANN001
        method,  # noqa: ANN001
        url,  # noqa: ANN001
        auth_state,  # noqa: ANN001
        **kwargs,  # noqa: ANN003
    ):
        response = await client.request(method, url, **kwargs)
        return response, auth_state

    monkeypatch.setattr(
        "app.services.source_balance.auth_session_provider.request_with_auto_refresh",
        fake_request_with_auto_refresh,
    )

    async def run() -> SourceBalanceResult:
        return await service.fetch_balance_with_auth_state(
            None,
            source,
            {"access_token": "fresh-token"},
            client=FakeClient(),
            allow_cached=False,
        )

    result = asyncio.run(run())

    assert calls == 1
    assert result.amount == 7.77


def test_fetch_balance_with_auth_state_uses_shared_client(monkeypatch) -> None:
    service = SourceBalanceService()
    source = build_source(
        source_id=2,
        platform="newapi",
        auth_state={"headers": {"New-Api-User": "1"}, "cookies": {"session": "x"}},
    )

    class FakeClient:
        async def request(self, method, url, headers=None, cookies=None, params=None, json=None):  # noqa: ANN001
            request = httpx.Request(method, url)
            return httpx.Response(200, request=request, json={"data": {"quota": 500000}})

    async def fake_request_with_auto_refresh(
        db,  # noqa: ANN001
        data_source,  # noqa: ANN001
        client,  # noqa: ANN001
        method,  # noqa: ANN001
        url,  # noqa: ANN001
        auth_state,  # noqa: ANN001
        **kwargs,  # noqa: ANN003
    ):
        response = await client.request(method, url, **kwargs)
        return response, auth_state

    monkeypatch.setattr(
        "app.services.source_balance.auth_session_provider.request_with_auto_refresh",
        fake_request_with_auto_refresh,
    )

    async def run() -> SourceBalanceResult:
        return await service.fetch_balance_with_auth_state(
            None,
            source,
            {"headers": {"New-Api-User": "1"}, "cookies": {"session": "x"}},
            client=FakeClient(),
        )

    result = asyncio.run(run())

    assert result.amount == 1
    assert result.unit == "quota_balance"


def test_fetch_balance_refreshes_auth_when_remote_reports_expired(monkeypatch) -> None:
    service = SourceBalanceService()
    source = build_source(
        source_id=3,
        platform="sub2api",
        auth_state={"access_token": "old-token"},
    )

    class FakeClient:
        def __init__(self) -> None:
            self.calls = 0

        async def request(self, method, url, headers=None, cookies=None, params=None, json=None):  # noqa: ANN001
            self.calls += 1
            request = httpx.Request(method, url, headers=headers or {})
            if self.calls == 1:
                return httpx.Response(401, request=request, json={"message": "token expired"})
            return httpx.Response(200, request=request, json={"data": {"balance": 8.8}})

    refreshed = False

    async def fake_refresh_if_still_current(db, data_source, previous_auth_state):  # noqa: ANN001
        nonlocal refreshed
        refreshed = True
        data_source.credential.auth_state_json = {"access_token": "new-token"}
        return data_source.credential.auth_state_json

    monkeypatch.setattr(
        "app.services.source_balance.auth_session_provider.refresh_auth_state_if_still_current",
        fake_refresh_if_still_current,
    )

    async def run() -> SourceBalanceResult:
        return await service.fetch_balance_with_auth_state(
            object(),
            source,
            {"access_token": "old-token"},
            client=FakeClient(),
        )

    result = asyncio.run(run())

    assert refreshed is True
    assert result.amount == 8.8


def test_fetch_balance_retries_after_transient_read_timeout(monkeypatch) -> None:
    service = SourceBalanceService()
    source = build_source(
        source_id=4,
        platform="newapi",
        auth_state={"headers": {"New-Api-User": "1"}, "cookies": {"session": "x"}},
    )

    class FakeClient:
        def __init__(self) -> None:
            self.calls = 0

        async def request(self, method, url, headers=None, cookies=None, params=None, json=None):  # noqa: ANN001
            self.calls += 1
            request = httpx.Request(method, url)
            if self.calls == 1:
                raise httpx.ReadTimeout("slow response", request=request)
            return httpx.Response(200, request=request, json={"data": {"quota": 1000000}})

    async def fake_request_with_auto_refresh(
        db,  # noqa: ANN001
        data_source,  # noqa: ANN001
        client,  # noqa: ANN001
        method,  # noqa: ANN001
        url,  # noqa: ANN001
        auth_state,  # noqa: ANN001
        **kwargs,  # noqa: ANN003
    ):
        response = await client.request(method, url, **kwargs)
        return response, auth_state

    monkeypatch.setattr(
        "app.services.source_balance.auth_session_provider.request_with_auto_refresh",
        fake_request_with_auto_refresh,
    )

    async def run() -> SourceBalanceResult:
        return await service.fetch_balance_with_auth_state(
            None,
            source,
            {"headers": {"New-Api-User": "1"}, "cookies": {"session": "x"}},
            client=FakeClient(),
        )

    result = asyncio.run(run())

    assert result.amount == 2
    assert result.unit == "quota_balance"


def test_fetch_balance_uses_single_refresh_for_parallel_requests(monkeypatch) -> None:
    service = SourceBalanceService()
    source = build_source(
        source_id=5,
        platform="sub2api",
        auth_state={"access_token": "old-token"},
    )
    refresh_calls = 0

    class FakeClient:
        def __init__(self) -> None:
            self.calls = 0

        async def request(self, method, url, headers=None, cookies=None, params=None, json=None):  # noqa: ANN001
            self.calls += 1
            request = httpx.Request(method, url, headers=headers or {})
            if self.calls == 1:
                return httpx.Response(401, request=request, json={"message": "token expired"})
            return httpx.Response(200, request=request, json={"data": {"balance": 9.9}})

    async def fake_refresh_if_still_current(db, data_source, previous_auth_state):  # noqa: ANN001
        nonlocal refresh_calls
        refresh_calls += 1
        data_source.credential.auth_state_json = {"access_token": "new-token"}
        return data_source.credential.auth_state_json

    monkeypatch.setattr(
        "app.services.source_balance.auth_session_provider.refresh_auth_state_if_still_current",
        fake_refresh_if_still_current,
    )

    async def run() -> tuple[SourceBalanceResult, SourceBalanceResult]:
        client = FakeClient()
        first = service.fetch_balance_with_auth_state(
            object(),
            source,
            {"access_token": "old-token"},
            client=client,
        )
        second = service.fetch_balance_with_auth_state(
            object(),
            source,
            {"access_token": "old-token"},
            client=client,
        )
        return await asyncio.gather(first, second)

    first_result, second_result = asyncio.run(run())

    assert refresh_calls == 1
    assert first_result.amount == 9.9
    assert second_result.amount == 9.9


def test_fetch_balance_total_budget_timeout(monkeypatch) -> None:
    service = SourceBalanceService()
    service.total_fetch_timeout_seconds = 0.01
    source = build_source(
        source_id=7,
        platform="sub2api",
        auth_state={"access_token": "slow-token"},
    )

    async def fake_fetch_balance_with_network_retry(client, db, data_source, auth_state):  # noqa: ANN001
        await asyncio.sleep(0.05)
        return SourceBalanceResult(amount=1.0, unit="balance", raw_value=1.0, raw_field="data.balance"), auth_state

    monkeypatch.setattr(service, "_fetch_balance_with_network_retry", fake_fetch_balance_with_network_retry)

    async def run() -> None:
        async with httpx.AsyncClient(timeout=service.request_timeout) as client:
            await service.fetch_balance_with_auth_state(
                None,
                source,
                {"access_token": "slow-token"},
                client=client,
                allow_cached=False,
            )

    try:
        asyncio.run(run())
        assert False, "expected timeout"
    except httpx.ReadTimeout as exc:
        assert "total balance fetch budget" in str(exc)
