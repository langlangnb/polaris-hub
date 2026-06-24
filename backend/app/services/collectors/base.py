from dataclasses import dataclass

import httpx
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.services.auth_session import auth_session_provider


@dataclass
class CollectResult:
    items: list[dict]
    meta: dict


class BaseCollector:
    async def request_json_with_auth(
        self,
        client: httpx.AsyncClient,
        db: Session | None,
        data_source: DataSource,
        auth_state: dict,
        method: str,
        url: str,
        *,
        headers: dict | None = None,
        cookies: dict | None = None,
        params: dict | None = None,
        json: dict | None = None,
    ) -> tuple[dict, dict]:
        response, refreshed_auth_state = await auth_session_provider.request_with_auto_refresh(
            db,
            data_source,
            client,
            method,
            url,
            auth_state,
            headers=headers,
            cookies=cookies,
            params=params,
            json=json,
        )
        return response.json(), refreshed_auth_state
