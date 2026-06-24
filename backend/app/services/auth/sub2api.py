import httpx

from app.services.auth.base import AuthProvider, AuthProviderError, AuthResult


class Sub2ApiAuthProvider(AuthProvider):
    default_paths = [
        "/api/v1/auth/login",
        "/auth/login",
        "/api/v1/auths/signin",
        "/api/auth/login",
    ]

    async def login(
        self,
        base_url: str,
        username: str,
        password: str,
        override_path: str | None = None,
        extra_payload: dict | None = None,
    ) -> AuthResult:
        errors: list[str] = []
        paths = [override_path] if override_path else self.default_paths
        async with httpx.AsyncClient(timeout=10) as client:
            for path in paths:
                if not path:
                    continue
                url = self._build_url(base_url, path)
                payload = self._build_payload(path, username, password, extra_payload)
                try:
                    data = await self._request_json(client, "POST", url, json=payload)
                    token = self._extract_token(data)
                    if token:
                        return AuthResult(
                            auth_mode="bearer",
                            auth_state={"access_token": token},
                            expires_at=self._default_expiry(),
                        )
                    if self._requires_2fa(data):
                        two_fa_code = (extra_payload or {}).get("code") or (extra_payload or {}).get("totp_code")
                        if two_fa_code and path.startswith("/auth/"):
                            two_fa_data = await self._request_json(
                                client,
                                "POST",
                                self._build_url(base_url, "/auth/login/2fa"),
                                json={"code": two_fa_code},
                            )
                            token = self._extract_token(two_fa_data)
                            if token:
                                return AuthResult(
                                    auth_mode="bearer",
                                    auth_state={"access_token": token},
                                    expires_at=self._default_expiry(),
                                )
                        errors.append(f"{path}: 需要 2FA 验证，请在附加参数 JSON 中提供 code")
                    else:
                        errors.append(f"{path}: 未找到 token")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{path}: {exc}")
        raise AuthProviderError("; ".join(errors) or "Sub2API 登录失败")

    def _build_payload(
        self,
        path: str,
        username: str,
        password: str,
        extra_payload: dict | None,
    ) -> dict:
        payload = {"password": password}
        if path.startswith("/auth/"):
            payload["account"] = username
        else:
            payload["email"] = username
        if extra_payload:
            payload.update(extra_payload)
        return payload

    def _extract_token(self, data: dict) -> str | None:
        return (
            data.get("data", {}).get("token")
            or data.get("token")
            or data.get("access_token")
            or data.get("data", {}).get("access_token")
        )

    def _requires_2fa(self, data: dict) -> bool:
        return bool(
            data.get("requires_2fa") is True
            or data.get("data", {}).get("requires_2fa") is True
        )
