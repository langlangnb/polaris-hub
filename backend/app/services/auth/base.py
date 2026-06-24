from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx


@dataclass
class AuthResult:
    auth_mode: str
    auth_state: dict
    expires_at: datetime | None
    message: str = "登录成功"


class AuthProviderError(Exception):
    pass


class AuthProvider:
    default_paths: list[str] = []

    def _build_url(self, base_url: str, path: str) -> str:
        return f"{base_url.rstrip('/')}/{path.lstrip('/')}"

    def _default_expiry(self) -> datetime:
        return datetime.now(timezone.utc) + timedelta(hours=12)

    async def login(
        self,
        base_url: str,
        username: str,
        password: str,
        override_path: str | None = None,
        extra_payload: dict | None = None,
    ) -> AuthResult:
        raise NotImplementedError

    async def _request_json(
        self,
        client: httpx.AsyncClient,
        method: str,
        url: str,
        **kwargs,
    ) -> dict:
        response = await client.request(method, url, **kwargs)
        response.raise_for_status()
        return response.json()
