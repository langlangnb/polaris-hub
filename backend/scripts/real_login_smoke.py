import asyncio
import json
import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.services.auth.newapi import NewApiAuthProvider
from app.services.auth.sub2api import Sub2ApiAuthProvider


def env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or value == "":
        raise RuntimeError(f"缺少环境变量: {name}")
    return value


def optional_json_env(name: str) -> dict | None:
    value = os.getenv(name)
    if not value:
        return None
    return json.loads(value)


async def main() -> None:
    sub_provider = Sub2ApiAuthProvider()
    newapi_provider = NewApiAuthProvider()

    print("--- sub2api login test ---")
    try:
        sub_result = await sub_provider.login(
            env("SUB2API_BASE_URL"),
            env("SUB2API_USERNAME"),
            env("SUB2API_PASSWORD"),
            override_path=os.getenv("SUB2API_LOGIN_PATH_OVERRIDE"),
            extra_payload=optional_json_env("SUB2API_EXTRA_LOGIN_JSON"),
        )
        sub_token = sub_result.auth_state.get("access_token", "")
        print(
            json.dumps(
                {
                    "auth_mode": sub_result.auth_mode,
                    "has_token": bool(sub_token),
                    "token_prefix": sub_token[:24],
                },
                ensure_ascii=False,
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(type(exc).__name__)
        print(str(exc))

    print("--- newapi login test ---")
    try:
        newapi_result = await newapi_provider.login(
            env("NEWAPI_BASE_URL"),
            env("NEWAPI_USERNAME"),
            env("NEWAPI_PASSWORD"),
            override_path=os.getenv("NEWAPI_LOGIN_PATH_OVERRIDE"),
            extra_payload=optional_json_env("NEWAPI_EXTRA_LOGIN_JSON"),
        )
        print(
            json.dumps(
                {
                    "auth_mode": newapi_result.auth_mode,
                    "cookies": list(newapi_result.auth_state.get("cookies", {}).keys()),
                    "headers": newapi_result.auth_state.get("headers", {}),
                },
                ensure_ascii=False,
            )
        )
    except Exception as exc:  # noqa: BLE001
        print(type(exc).__name__)
        print(str(exc))


if __name__ == "__main__":
    asyncio.run(main())
