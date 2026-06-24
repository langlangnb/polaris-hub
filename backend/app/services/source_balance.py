from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import asyncio
import re

import httpx
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.services.auth_session import auth_session_provider
from app.utils.time import ensure_utc_datetime


@dataclass
class SourceBalanceResult:
    amount: float | None
    unit: str
    raw_value: float | int | None
    raw_field: str | None


class SourceBalanceService:
    def __init__(self) -> None:
        self.cache_ttl = timedelta(seconds=8)
        self.force_refresh_dedupe_ttl = timedelta(milliseconds=1500)
        self.stale_cache_ttl = timedelta(minutes=15)
        self.request_timeout = httpx.Timeout(connect=6.0, read=12.0, write=10.0, pool=6.0)
        self.total_fetch_timeout_seconds = 25.0
        self.network_retry_attempts = 3
        self.cache: dict[int, tuple[datetime, SourceBalanceResult]] = {}
        self._balance_locks: dict[int, asyncio.Lock] = {}

    def _utcnow(self) -> datetime:
        return datetime.now(timezone.utc)

    def _get_balance_lock(self, data_source_id: int) -> asyncio.Lock:
        if data_source_id not in self._balance_locks:
            self._balance_locks[data_source_id] = asyncio.Lock()
        return self._balance_locks[data_source_id]

    async def fetch_balance(self, db: Session, data_source: DataSource) -> SourceBalanceResult:
        cached = self.get_cached_balance(data_source.id, data_source)
        if cached is not None:
            return cached

        async with self._get_balance_lock(data_source.id):
            cached = self.get_cached_balance(data_source.id, data_source)
            if cached is not None:
                return cached
            auth_state = await auth_session_provider.ensure_auth_state(db, data_source)
            async with httpx.AsyncClient(timeout=self.request_timeout) as client:
                result, _ = await self._fetch_balance_with_budget(
                    client,
                    db,
                    data_source,
                    auth_state,
                )
            self.set_cached_balance(data_source.id, result)
            return result

    async def fetch_balance_with_auth_state(
        self,
        db: Session | None,
        data_source: DataSource,
        auth_state: dict,
        client: httpx.AsyncClient | None = None,
        *,
        allow_cached: bool = True,
    ) -> SourceBalanceResult:
        requested_at = self._utcnow()
        cached = self.get_cached_balance(data_source.id, data_source) if allow_cached else None
        if cached is not None:
            return cached

        async with self._get_balance_lock(data_source.id):
            cached = (
                self.get_cached_balance(data_source.id, data_source)
                if allow_cached
                else self._get_memory_cached_balance_after(data_source.id, requested_at)
            )
            if cached is not None:
                return cached

            if client is not None:
                result, _ = await self._fetch_balance_with_budget(client, db, data_source, auth_state)
            else:
                async with httpx.AsyncClient(timeout=self.request_timeout) as internal_client:
                    result, _ = await self._fetch_balance_with_budget(
                        internal_client,
                        db,
                        data_source,
                        auth_state,
                    )
            self.set_cached_balance(data_source.id, result)
            return result

    async def force_refresh_balance_with_auth_state(
        self,
        db: Session | None,
        data_source: DataSource,
        auth_state: dict,
        client: httpx.AsyncClient | None = None,
    ) -> SourceBalanceResult:
        return await self.fetch_balance_with_auth_state(
            db,
            data_source,
            auth_state,
            client=client,
            allow_cached=False,
        )

    def mark_balance_stale(self, data_source_id: int) -> None:
        cached = self.cache.get(data_source_id)
        if cached is None:
            return

        cached_at, result = cached
        normalized_cached_at = ensure_utc_datetime(cached_at) or self._utcnow()
        now = self._utcnow()
        if now - normalized_cached_at > self.stale_cache_ttl:
            self.clear_cached_balance(data_source_id)
            return

        stale_at = normalized_cached_at
        if now - normalized_cached_at <= self.cache_ttl:
            stale_at = now - self.cache_ttl - timedelta(milliseconds=1)
        self.cache[data_source_id] = (stale_at, result)

    async def refresh_balance(self, db: Session, data_source: DataSource) -> SourceBalanceResult:
        async with self._get_balance_lock(data_source.id):
            self.mark_balance_stale(data_source.id)
            auth_state = await auth_session_provider.ensure_auth_state(db, data_source)
            async with httpx.AsyncClient(timeout=self.request_timeout) as client:
                result, _ = await self._fetch_balance_with_budget(
                    client,
                    db,
                    data_source,
                    auth_state,
                )
            self.set_cached_balance(data_source.id, result)
            return result

    async def sync_balance_snapshot(self, db: Session, data_source: DataSource) -> SourceBalanceResult:
        balance = await self.refresh_balance(db, data_source)
        self.persist_balance_snapshot(db, data_source, balance)
        data_source.health_status = "healthy"
        data_source.last_error = None
        db.add(data_source)
        db.commit()
        db.refresh(data_source)
        return balance

    def persist_error_state(self, db: Session, data_source: DataSource, error: Exception) -> str:
        message = self.format_error(error)
        data_source.health_status = "degraded" if data_source.cached_balance_updated_at else "error"
        data_source.last_error = message
        db.add(data_source)
        db.commit()
        db.refresh(data_source)
        return message

    def format_error(self, error: Exception) -> str:
        if isinstance(error, httpx.TimeoutException):
            if isinstance(error, httpx.ConnectTimeout):
                return "余额请求超时：连接远端站点超时，请检查目标站点是否可达、DNS 是否正常、网络是否阻断"
            if isinstance(error, httpx.ReadTimeout):
                return "余额请求超时：远端站点响应过慢，读取响应超时"
            if isinstance(error, httpx.WriteTimeout):
                return "余额请求超时：请求发送到远端站点时超时"
            if isinstance(error, httpx.PoolTimeout):
                return "余额请求超时：本地连接池等待超时，请稍后重试"
            return f"余额请求超时：{self._short_text(self._redact_sensitive_text(error), 100)}"

        if isinstance(error, httpx.HTTPStatusError):
            response = error.response
            status_text = f"HTTP {response.status_code}"
            try:
                payload = response.json()
            except Exception:  # noqa: BLE001
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            message = (
                payload.get("message")
                or payload.get("msg")
                or payload.get("error")
                or payload.get("detail")
                or response.text
            )
            message_text = self._short_text(self._redact_sensitive_text(message), 100)
            suffix = f" - {message_text}" if message_text else ""
            return f"余额请求失败：{status_text}{suffix}"

        return f"余额请求失败：{self._short_text(self._redact_sensitive_text(error), 100)}"

    async def _fetch_balance_with_budget(
        self,
        client: httpx.AsyncClient,
        db: Session | None,
        data_source: DataSource,
        auth_state: dict,
    ) -> tuple[SourceBalanceResult, dict]:
        try:
            return await asyncio.wait_for(
                self._fetch_balance_with_network_retry(client, db, data_source, auth_state),
                timeout=self.total_fetch_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise httpx.ReadTimeout(
                f"total balance fetch budget {self.total_fetch_timeout_seconds:.1f}s exceeded",
                request=httpx.Request("GET", self._build_balance_url(data_source)),
            ) from exc

    def get_display_cached_balance(self, data_source: DataSource) -> SourceBalanceResult | None:
        persisted = self._get_persisted_cached_balance(data_source)
        if persisted is None:
            return None
        result, cached_at = persisted
        self.set_cached_balance(data_source.id, result, cached_at=cached_at)
        return result

    def get_persisted_cached_balance(self, data_source: DataSource) -> SourceBalanceResult | None:
        persisted = self._get_persisted_cached_balance(data_source)
        if persisted is None:
            return None
        result, _ = persisted
        return result

    def is_display_balance_stale(self, data_source: DataSource) -> bool:
        persisted = self._get_persisted_cached_balance(data_source)
        if persisted is None:
            return False
        _, cached_at = persisted
        return self._utcnow() - cached_at > self.stale_cache_ttl

    def persist_balance_snapshot(
        self,
        db: Session,
        data_source: DataSource,
        result: SourceBalanceResult,
        *,
        captured_at: datetime | None = None,
    ) -> None:
        snapshot_time = ensure_utc_datetime(captured_at) or self._utcnow()
        data_source.cached_balance_amount = result.amount
        data_source.cached_balance_unit = result.unit
        data_source.cached_balance_raw = result.raw_value
        data_source.cached_balance_updated_at = snapshot_time
        db.add(data_source)
        self.set_cached_balance(data_source.id, result, cached_at=snapshot_time)

    async def _fetch_balance_with_network_retry(
        self,
        client: httpx.AsyncClient,
        db: Session | None,
        data_source: DataSource,
        auth_state: dict,
    ) -> tuple[SourceBalanceResult, dict]:
        last_error: Exception | None = None
        current_auth_state = auth_state

        for attempt_index in range(self.network_retry_attempts):
            try:
                return await self._fetch_balance_with_client(client, db, data_source, current_auth_state)
            except (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
                last_error = exc
                if attempt_index == self.network_retry_attempts - 1:
                    raise
                await asyncio.sleep(0.2 * (attempt_index + 1))
            except httpx.RequestError as exc:
                last_error = exc
                if attempt_index == self.network_retry_attempts - 1:
                    raise
                await asyncio.sleep(0.15 * (attempt_index + 1))
            except (httpx.HTTPStatusError, ValueError) as exc:
                last_error = exc
                raise

        if last_error is not None:
            raise last_error
        raise RuntimeError("余额请求失败：未知网络错误")

    async def _fetch_balance_with_client(
        self,
        client: httpx.AsyncClient,
        db: Session | None,
        data_source: DataSource,
        auth_state: dict,
    ) -> tuple[SourceBalanceResult, dict]:
        if data_source.platform == "sub2api":
            response, refreshed_auth_state = await auth_session_provider.request_with_auto_refresh(
                db,
                data_source,
                client,
                "GET",
                f"{data_source.base_url.rstrip('/')}/api/v1/auth/me",
                auth_state,
                params={"timezone": data_source.timezone},
            )
            payload = response.json()
            balance = float(payload.get("data", {}).get("balance", 0) or 0)
            return (
                SourceBalanceResult(
                    amount=balance,
                    unit="balance",
                    raw_value=balance,
                    raw_field="data.balance",
                ),
                refreshed_auth_state,
            )

        response, refreshed_auth_state = await auth_session_provider.request_with_auto_refresh(
            db,
            data_source,
            client,
            "GET",
            f"{data_source.base_url.rstrip('/')}/api/user/self",
            auth_state,
        )
        payload = response.json()
        quota = payload.get("data", {}).get("quota")
        quota_value = float(quota or 0)
        return (
            SourceBalanceResult(
                amount=self._convert_newapi_quota_to_balance(quota_value),
                unit="quota_balance",
                raw_value=quota_value,
                raw_field="data.quota",
            ),
            refreshed_auth_state,
        )

    def _convert_newapi_quota_to_balance(self, quota: float) -> float:
        return quota / 500000

    def _build_balance_url(self, data_source: DataSource) -> str:
        if data_source.platform == "sub2api":
            return f"{data_source.base_url.rstrip('/')}/api/v1/auth/me"
        return f"{data_source.base_url.rstrip('/')}/api/user/self"

    def get_cached_balance(
        self,
        data_source_id: int,
        data_source: DataSource | None = None,
    ) -> SourceBalanceResult | None:
        cached = self._get_memory_cached_balance(data_source_id)
        if cached is not None:
            return cached
        if data_source is None:
            return None

        persisted = self._get_persisted_cached_balance(data_source)
        if persisted is None:
            return None
        result, cached_at = persisted
        if self._utcnow() - cached_at > self.cache_ttl:
            return None
        self.set_cached_balance(data_source_id, result, cached_at=cached_at)
        return result

    def get_stale_cached_balance(
        self,
        data_source_id: int,
        data_source: DataSource | None = None,
    ) -> SourceBalanceResult | None:
        cached = self._get_memory_cached_balance(data_source_id, allow_stale=True)
        if cached is not None:
            return cached
        if data_source is None:
            return None

        persisted = self._get_persisted_cached_balance(data_source)
        if persisted is None:
            return None
        result, cached_at = persisted
        if self._utcnow() - cached_at > self.stale_cache_ttl:
            return None
        self.set_cached_balance(data_source_id, result, cached_at=cached_at)
        return result

    def set_cached_balance(
        self,
        data_source_id: int,
        result: SourceBalanceResult,
        *,
        cached_at: datetime | None = None,
    ) -> None:
        normalized_cached_at = ensure_utc_datetime(cached_at) or self._utcnow()
        self.cache[data_source_id] = (normalized_cached_at, result)

    def clear_cached_balance(self, data_source_id: int) -> None:
        self.cache.pop(data_source_id, None)

    def _get_memory_cached_balance(
        self,
        data_source_id: int,
        *,
        allow_stale: bool = False,
    ) -> SourceBalanceResult | None:
        cached = self.cache.get(data_source_id)
        if cached is None:
            return None
        cached_at, result = cached
        age = self._utcnow() - cached_at
        if age > self.stale_cache_ttl:
            self.clear_cached_balance(data_source_id)
            return None
        if not allow_stale and age > self.cache_ttl:
            return None
        return result

    def _get_memory_cached_balance_after(
        self,
        data_source_id: int,
        not_before: datetime,
    ) -> SourceBalanceResult | None:
        cached = self.cache.get(data_source_id)
        if cached is None:
            return None

        cached_at, result = cached
        normalized_cached_at = ensure_utc_datetime(cached_at)
        normalized_not_before = ensure_utc_datetime(not_before)
        if normalized_cached_at is None or normalized_not_before is None:
            return None
        if normalized_cached_at < normalized_not_before:
            return None
        if self._utcnow() - normalized_cached_at > self.force_refresh_dedupe_ttl:
            return None
        return result

    def _get_persisted_cached_balance(
        self,
        data_source: DataSource,
    ) -> tuple[SourceBalanceResult, datetime] | None:
        cached_at = ensure_utc_datetime(data_source.cached_balance_updated_at)
        if cached_at is None:
            return None
        if (
            data_source.cached_balance_amount is None
            and data_source.cached_balance_raw is None
            and not data_source.cached_balance_unit
        ):
            return None

        result = SourceBalanceResult(
            amount=float(data_source.cached_balance_amount) if data_source.cached_balance_amount is not None else None,
            unit=data_source.cached_balance_unit or "balance",
            raw_value=float(data_source.cached_balance_raw) if data_source.cached_balance_raw is not None else None,
            raw_field=None,
        )
        return result, cached_at

    def _short_text(self, value: str | None, limit: int = 120) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        if len(text) <= limit:
            return text
        return f"{text[: limit - 1]}..."

    def _redact_sensitive_text(self, value: object) -> str:
        text = str(value or "")
        if not text:
            return ""

        redacted = re.sub(
            r"(?i)\b(authorization)\s*[:=]\s*bearer\s+[^,\s;]+",
            r"\1: Bearer ***",
            text,
        )
        redacted = re.sub(
            r"(?i)\b(access[_-]?token|token|session|cookie|password|passwd|pwd)\b\s*[:=]\s*[^,\s;&]+",
            r"\1=***",
            redacted,
        )
        redacted = re.sub(
            r"(?i)(access[_-]?token|token|session|cookie|password|passwd|pwd)%22?%3A%22?[^,%}&]+",
            r"\1%3A***",
            redacted,
        )
        return redacted


source_balance_service = SourceBalanceService()
