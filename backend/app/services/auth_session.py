import asyncio
from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.services.auth.base import AuthProvider
from app.services.auth.newapi import NewApiAuthProvider
from app.services.auth.sub2api import Sub2ApiAuthProvider
from app.services.credentials import CredentialCipher


class AuthSessionProvider:
    def __init__(self) -> None:
        self.providers: dict[str, AuthProvider] = {
            "sub2api": Sub2ApiAuthProvider(),
            "newapi": NewApiAuthProvider(),
        }
        self._refresh_locks: dict[int, asyncio.Lock] = {}

    def get_provider(self, platform: str) -> AuthProvider:
        provider = self.providers.get(platform)
        if provider is None:
            raise ValueError(f"不支持的平台: {platform}")
        return provider

    async def ensure_auth_state(self, db: Session | None, data_source: DataSource) -> dict:
        credential = data_source.credential
        if credential is None:
            raise ValueError("数据源未配置凭证")

        reusable_auth_state = self.get_reusable_auth_state(data_source)
        if reusable_auth_state is not None:
            return reusable_auth_state

        if db is None:
            raise ValueError("当前登录态不可用，且无法自动刷新")

        refreshed_auth_state = await self.refresh_auth_state_if_still_current(
            db,
            data_source,
            credential.auth_state_json or {},
        )
        if not self.is_auth_state_usable(data_source, refreshed_auth_state):
            raise ValueError("自动登录后仍未拿到可用登录态")
        return refreshed_auth_state

    def get_reusable_auth_state(self, data_source: DataSource) -> dict | None:
        credential = data_source.credential
        if credential is None:
            return None

        current_auth_state = credential.auth_state_json or {}
        if self.is_auth_state_usable(data_source, current_auth_state):
            return current_auth_state
        return None

    def is_auth_state_usable(self, data_source: DataSource, auth_state: dict | None) -> bool:
        if not auth_state:
            return False
        if data_source.platform == "sub2api":
            return bool(str(auth_state.get("access_token", "")).strip())
        cookies = auth_state.get("cookies") or {}
        return bool(str(cookies.get("session", "")).strip())

    def can_auto_login(self, data_source: DataSource) -> bool:
        credential = data_source.credential
        if credential is None:
            return False

        username = str(credential.username or "").strip()
        if not username or username == "__manual__":
            return False

        try:
            password = CredentialCipher.decrypt(credential.password_encrypted)
        except Exception:  # noqa: BLE001
            return False

        password = str(password or "").strip()
        return bool(password and password != "__manual__")

    def _get_refresh_lock(self, data_source_id: int) -> asyncio.Lock:
        if data_source_id not in self._refresh_locks:
            self._refresh_locks[data_source_id] = asyncio.Lock()
        return self._refresh_locks[data_source_id]

    def _extract_message_candidates(self, response: httpx.Response, payload: dict) -> list[str]:
        data = payload.get("data")
        nested_data = data if isinstance(data, dict) else {}
        candidates = [
            str(payload.get("message", "")).lower(),
            str(payload.get("msg", "")).lower(),
            str(payload.get("error", "")).lower(),
            str(payload.get("detail", "")).lower(),
            str(payload.get("message_text", "")).lower(),
            str(nested_data.get("message", "")).lower(),
            str(nested_data.get("msg", "")).lower(),
            str(nested_data.get("error", "")).lower(),
            str(nested_data.get("detail", "")).lower(),
        ]
        response_text = response.text.strip().lower() if response.text else ""
        if response_text:
            candidates.append(response_text[:500])
        return [candidate for candidate in candidates if candidate]

    def is_auth_expired_response(
        self,
        data_source: DataSource,
        response: httpx.Response | None = None,
        error: Exception | None = None,
    ) -> bool:
        if response is None and isinstance(error, httpx.HTTPStatusError):
            response = error.response
        if response is None:
            return False

        payload: dict = {}
        try:
            payload = response.json()
        except Exception:  # noqa: BLE001
            payload = {}

        if response.status_code in {401, 403, 419, 440}:
            return True

        message_candidates = self._extract_message_candidates(response, payload)
        sub2api_markers = (
            "invalid jwt",
            "jwt expired",
            "token expired",
            "invalid token",
            "unauthorized",
            "please login",
            "login required",
            "auth failed",
            "未登录",
            "请先登录",
            "登录失效",
            "登录已过期",
            "令牌已过期",
            "token已过期",
            "token 已过期",
            "token已失效",
            "token 已失效",
        )
        newapi_markers = (
            "please login",
            "not logged in",
            "unauthorized",
            "invalid token",
            "session expired",
            "invalid session",
            "cookie expired",
            "未登录",
            "请先登录",
            "请登录",
            "登录失效",
            "会话已过期",
            "会话已失效",
            "session已过期",
            "session 已过期",
            "session已失效",
            "session 已失效",
        )
        markers = sub2api_markers if data_source.platform == "sub2api" else newapi_markers
        return any(any(marker in candidate for marker in markers) for candidate in message_candidates)

    def build_auth_request(
        self,
        data_source: DataSource,
        auth_state: dict,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
    ) -> tuple[dict, dict]:
        merged_headers = dict(headers or {})
        merged_cookies = dict(cookies or {})
        if data_source.platform == "sub2api":
            merged_headers["Authorization"] = f"Bearer {auth_state['access_token']}"
            return merged_headers, merged_cookies

        merged_headers.update(auth_state.get("headers", {}))
        merged_cookies.update(auth_state.get("cookies", {}))
        return merged_headers, merged_cookies

    async def refresh_auth_state_if_still_current(
        self,
        db: Session,
        data_source: DataSource,
        previous_auth_state: dict | None,
    ) -> dict:
        lock = self._get_refresh_lock(data_source.id)
        async with lock:
            current_auth_state = self.get_reusable_auth_state(data_source)
            if current_auth_state and current_auth_state != (previous_auth_state or {}):
                return current_auth_state

            await self.refresh_auth_state(db, data_source)
            db.refresh(data_source)
            refreshed_auth_state = data_source.credential.auth_state_json if data_source.credential else {}
            return refreshed_auth_state or {}

    async def refresh_auth_state(self, db: Session, data_source: DataSource) -> None:
        credential = data_source.credential
        if credential is None:
            raise ValueError("数据源未配置凭证")
        if not self.can_auto_login(data_source):
            raise ValueError("当前数据源未配置可自动续登的账号密码")

        provider = self.get_provider(data_source.platform)
        password = CredentialCipher.decrypt(credential.password_encrypted)
        result = await provider.login(
            data_source.base_url,
            credential.username,
            password,
            override_path=data_source.login_path_override,
            extra_payload=credential.extra_login_payload_json,
        )
        credential.auth_mode = result.auth_mode
        credential.auth_state_json = result.auth_state
        credential.auth_expires_at = result.expires_at
        data_source.last_login_at = datetime.now(timezone.utc)
        data_source.health_status = "healthy"
        data_source.last_error = None
        db.add(credential)
        db.add(data_source)
        db.commit()

    async def request_with_auto_refresh(
        self,
        db: Session | None,
        data_source: DataSource,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        auth_state: dict,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        params: dict | None = None,
        json: dict | None = None,
    ) -> tuple[httpx.Response, dict]:
        current_auth_state = auth_state or {}
        if not self.is_auth_state_usable(data_source, current_auth_state):
            if db is None:
                raise ValueError("当前登录态不可用，且无法自动刷新")
            current_auth_state = await self.refresh_auth_state_if_still_current(
                db,
                data_source,
                current_auth_state,
            )

        request_headers, request_cookies = self.build_auth_request(
            data_source,
            current_auth_state,
            headers=headers,
            cookies=cookies,
        )
        response = await client.request(
            method,
            url,
            headers=request_headers,
            cookies=request_cookies,
            params=params,
            json=json,
        )

        if not self.is_auth_expired_response(data_source, response=response):
            response.raise_for_status()
            return response, current_auth_state

        if db is None:
            if response.is_error:
                response.raise_for_status()
            raise ValueError("远端登录态已失效，且无法自动刷新")

        refreshed_auth_state = await self.refresh_auth_state_if_still_current(
            db,
            data_source,
            current_auth_state,
        )
        retry_headers, retry_cookies = self.build_auth_request(
            data_source,
            refreshed_auth_state,
            headers=headers,
            cookies=cookies,
        )
        retry_response = await client.request(
            method,
            url,
            headers=retry_headers,
            cookies=retry_cookies,
            params=params,
            json=json,
        )

        if self.is_auth_expired_response(data_source, response=retry_response):
            if retry_response.is_error:
                retry_response.raise_for_status()
            raise ValueError("远端登录态失效，自动重登后仍不可用")

        retry_response.raise_for_status()
        return retry_response, refreshed_auth_state


auth_session_provider = AuthSessionProvider()
