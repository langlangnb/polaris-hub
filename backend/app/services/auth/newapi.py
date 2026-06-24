from http.cookies import SimpleCookie

import httpx

from app.services.auth.base import AuthProvider, AuthProviderError, AuthResult


class NewApiAuthProvider(AuthProvider):
    default_paths = [
        "/api/user/login?turnstile=",
        "/api/login",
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
                url, payload = self._prepare_request(url, username, password, extra_payload)
                try:
                    response = await client.post(url, json=payload)
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{path}: request failed: {exc}")
                    continue

                data = self._safe_json(response)
                if response.is_error:
                    errors.append(self._format_http_error(path, response, data))
                    continue

                if data.get("success") and data.get("data", {}).get("require_2fa"):
                    two_fa_code = (extra_payload or {}).get("code")
                    if not two_fa_code:
                        errors.append(f"{path}: login requires 2FA, but extra_login_payload_json.code is missing")
                        continue
                    try:
                        second_response = await client.post(
                            self._build_url(base_url, "/api/user/login/2fa"),
                            json={"code": two_fa_code},
                        )
                    except Exception as exc:  # noqa: BLE001
                        errors.append(f"{path} -> /api/user/login/2fa: request failed: {exc}")
                        continue

                    second_data = self._safe_json(second_response)
                    if second_response.is_error:
                        errors.append(
                            self._format_http_error(
                                f"{path} -> /api/user/login/2fa",
                                second_response,
                                second_data,
                            )
                        )
                        continue

                    session_cookie = self._extract_session_cookie(second_response, second_data)
                    user_id = self._extract_user_id(second_data, payload)
                    if session_cookie:
                        return AuthResult(
                            auth_mode="cookie_header",
                            auth_state={
                                "cookies": {"session": session_cookie},
                                "headers": {"New-Api-User": str(user_id)} if user_id else {},
                            },
                            expires_at=self._default_expiry(),
                        )
                    errors.append(
                        self._format_missing_session_error(
                            f"{path} -> /api/user/login/2fa",
                            second_response,
                            second_data,
                        )
                    )
                    continue

                session_cookie = self._extract_session_cookie(response, data)
                user_id = self._extract_user_id(data, payload)
                if session_cookie:
                    return AuthResult(
                        auth_mode="cookie_header",
                        auth_state={
                            "cookies": {"session": session_cookie},
                            "headers": {"New-Api-User": str(user_id)} if user_id else {},
                        },
                        expires_at=self._default_expiry(),
                    )

                errors.append(self._format_missing_session_error(path, response, data))

        raise AuthProviderError("; ".join(errors) or "NewAPI login failed")

    def _prepare_request(
        self,
        url: str,
        username: str,
        password: str,
        extra_payload: dict | None,
    ) -> tuple[str, dict]:
        payload = {"username": username, "password": password}
        if extra_payload:
            payload.update(extra_payload)
        turnstile_token = str(payload.pop("turnstile", "")) if "turnstile" in payload else ""
        if "/api/user/login" in url and "turnstile=" in url:
            url = url.split("turnstile=", 1)[0] + f"turnstile={turnstile_token}"
        return url, payload

    def _safe_json(self, response: httpx.Response) -> dict:
        try:
            data = response.json()
        except Exception:  # noqa: BLE001
            return {}
        return data if isinstance(data, dict) else {}

    def _extract_session_cookie(self, response: httpx.Response, data: dict) -> str | None:
        session_cookie = response.cookies.get("session")
        if session_cookie:
            return str(session_cookie)

        for set_cookie in response.headers.get_list("set-cookie"):
            cookie = SimpleCookie()
            cookie.load(set_cookie)
            morsel = cookie.get("session")
            if morsel and morsel.value:
                return str(morsel.value)

        nested_data = data.get("data") if isinstance(data.get("data"), dict) else {}
        nested_user = nested_data.get("user") if isinstance(nested_data.get("user"), dict) else {}
        for candidate in (
            data.get("cookies"),
            nested_data.get("cookies"),
            nested_user.get("cookies"),
        ):
            if isinstance(candidate, dict):
                value = candidate.get("session")
                if value:
                    return str(value)

        for value in (
            data.get("session"),
            nested_data.get("session"),
            data.get("session_cookie"),
            nested_data.get("session_cookie"),
        ):
            if value is not None and str(value).strip():
                return str(value).strip()
        return None

    def _extract_user_id(self, data: dict, payload: dict | None = None) -> str | None:
        nested_data = data.get("data") if isinstance(data.get("data"), dict) else {}
        nested_user = nested_data.get("user") if isinstance(nested_data.get("user"), dict) else {}
        candidates = [
            nested_data.get("id"),
            data.get("id"),
            nested_user.get("id"),
            nested_data.get("user_id"),
            data.get("user_id"),
            nested_user.get("user_id"),
        ]
        if payload:
            candidates.extend(
                [
                    payload.get("id"),
                    payload.get("user_id"),
                    payload.get("new_api_user"),
                    payload.get("newApiUser"),
                ]
            )
        for value in candidates:
            if value is None:
                continue
            normalized = str(value).strip()
            if normalized:
                return normalized
        return None

    def _extract_message(self, data: dict) -> str | None:
        nested_data = data.get("data") if isinstance(data.get("data"), dict) else {}
        nested_user = nested_data.get("user") if isinstance(nested_data.get("user"), dict) else {}
        for value in (
            data.get("message"),
            data.get("msg"),
            data.get("error"),
            data.get("detail"),
            nested_data.get("message"),
            nested_data.get("msg"),
            nested_data.get("error"),
            nested_data.get("detail"),
            nested_user.get("message"),
        ):
            if value is None:
                continue
            text = str(value).strip()
            if text:
                return text
        return None

    def _format_missing_session_error(
        self,
        path: str,
        response: httpx.Response,
        data: dict,
    ) -> str:
        suffix = ""
        message = self._extract_message(data)
        if message:
            suffix = f", message={message}"
        success_flag = data.get("success")
        if success_flag is not None:
            suffix += f", success={success_flag}"
        return f"{path}: HTTP {response.status_code}, login response missing session cookie{suffix}"

    def _format_http_error(
        self,
        path: str,
        response: httpx.Response,
        data: dict,
    ) -> str:
        message = self._extract_message(data)
        if message:
            return f"{path}: HTTP {response.status_code}, message={message}"
        return f"{path}: HTTP {response.status_code}, body={response.text[:200]}"
