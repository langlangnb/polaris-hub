from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.services.auth_session import auth_session_provider
from app.services.collectors.base import BaseCollector
from app.services.normalizers.group_rates import group_rate_normalizer


class UpstreamSub2ApiCollector(BaseCollector):
    async def sync_rates(self, db: Session, data_source: DataSource) -> dict:
        auth_state = await auth_session_provider.ensure_auth_state(db, data_source)
        async with httpx.AsyncClient(timeout=15) as client:
            payload, _ = await self._fetch_groups_payload(client, db, data_source, auth_state)
        items = payload.get("data", [])
        result = group_rate_normalizer.save_snapshots(
            db,
            data_source,
            items,
            platform="sub2api",
            captured_at=datetime.now(timezone.utc),
        )
        db.commit()
        return result

    async def _fetch_groups_payload(
        self,
        client: httpx.AsyncClient,
        db: Session,
        data_source: DataSource,
        auth_state: dict,
    ) -> tuple[dict, dict]:
        url = f"{data_source.base_url.rstrip('/')}{data_source.group_path_override or '/api/v1/groups/available'}"
        return await self.request_json_with_auth(
            client,
            db,
            data_source,
            auth_state,
            "GET",
            url,
            params={"timezone": data_source.timezone},
        )


upstream_sub2api_collector = UpstreamSub2ApiCollector()
