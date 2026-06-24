import asyncio
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, func, select

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.database import SessionLocal
from app.models.customer import (
    Customer,
    CustomerBalanceHistory,
    CustomerBalanceSnapshot,
    CustomerUsageSnapshot,
)
from app.models.data_source import DataSource, SourceCredential
from app.models.group_rate import GroupRateSnapshot
from app.models.sync_log import SyncLog
from app.services.credentials import CredentialCipher
from app.services.collectors.own_sub2api_admin import own_sub2api_admin_collector
from app.services.collectors.upstream_newapi import upstream_newapi_collector
from app.services.collectors.upstream_sub2api import upstream_sub2api_collector


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"缺少环境变量: {name}")
    return value


def optional_json_env(name: str) -> dict | None:
    value = os.getenv(name)
    if not value:
        return None
    return json.loads(value)


def build_source(
    *,
    name: str,
    source_kind: str,
    platform: str,
    base_url: str,
    username: str,
    password: str,
    auth_mode: str,
    auth_state_json: dict,
    login_path_override: str | None = None,
    group_path_override: str | None = None,
    extra_login_payload_json: dict | None = None,
) -> DataSource:
    return DataSource(
        name=name,
        source_kind=source_kind,
        platform=platform,
        base_url=base_url,
        login_path_override=login_path_override,
        group_path_override=group_path_override,
        timezone="Asia/Shanghai",
        is_enabled=True,
        health_status="healthy",
        credential=SourceCredential(
            username=username,
            password_encrypted=CredentialCipher.encrypt(password),
            auth_mode=auth_mode,
            auth_state_json=auth_state_json,
            auth_expires_at=datetime.now(timezone.utc) + timedelta(days=7),
            extra_login_payload_json=extra_login_payload_json,
        ),
    )


def clear_previous_data(db) -> None:
    for model in (
        SyncLog,
        GroupRateSnapshot,
        CustomerBalanceHistory,
        CustomerUsageSnapshot,
        CustomerBalanceSnapshot,
        Customer,
        SourceCredential,
        DataSource,
    ):
        db.execute(delete(model))
    db.commit()


def print_counts(db) -> None:
    counts = {
        "data_sources": db.scalar(select(func.count()).select_from(DataSource)),
        "customers": db.scalar(select(func.count()).select_from(Customer)),
        "balance_snapshots": db.scalar(select(func.count()).select_from(CustomerBalanceSnapshot)),
        "usage_snapshots": db.scalar(select(func.count()).select_from(CustomerUsageSnapshot)),
        "balance_history": db.scalar(select(func.count()).select_from(CustomerBalanceHistory)),
        "group_rate_snapshots": db.scalar(select(func.count()).select_from(GroupRateSnapshot)),
        "sync_logs": db.scalar(select(func.count()).select_from(SyncLog)),
    }
    print(json.dumps(counts, ensure_ascii=False, indent=2))


async def main() -> None:
    own_source = build_source(
        name="自有 sub2api",
        source_kind="own_customer",
        platform="sub2api",
        base_url=require_env("REAL_OWN_SUB2API_BASE_URL"),
        username=os.getenv("REAL_OWN_SUB2API_USERNAME", "admin"),
        password=os.getenv("REAL_OWN_SUB2API_PASSWORD", "placeholder"),
        auth_mode="bearer",
        auth_state_json={"access_token": require_env("REAL_OWN_SUB2API_TOKEN")},
    )
    upstream_sub2api_source = build_source(
        name="上游 sub2api",
        source_kind="upstream_rate",
        platform="sub2api",
        base_url=require_env("REAL_UPSTREAM_SUB2API_BASE_URL"),
        username=os.getenv("REAL_UPSTREAM_SUB2API_USERNAME", "user"),
        password=os.getenv("REAL_UPSTREAM_SUB2API_PASSWORD", "placeholder"),
        auth_mode="bearer",
        auth_state_json={"access_token": require_env("REAL_UPSTREAM_SUB2API_TOKEN")},
        group_path_override=os.getenv("REAL_UPSTREAM_SUB2API_GROUP_PATH"),
    )
    newapi_headers = {"New-Api-User": require_env("REAL_UPSTREAM_NEWAPI_USER_ID")}
    upstream_newapi_source = build_source(
        name="上游 newapi",
        source_kind="upstream_rate",
        platform="newapi",
        base_url=require_env("REAL_UPSTREAM_NEWAPI_BASE_URL"),
        username=os.getenv("REAL_UPSTREAM_NEWAPI_USERNAME", "user"),
        password=os.getenv("REAL_UPSTREAM_NEWAPI_PASSWORD", "placeholder"),
        auth_mode="cookie_header",
        auth_state_json={
            "cookies": {"session": require_env("REAL_UPSTREAM_NEWAPI_SESSION")},
            "headers": newapi_headers,
        },
        group_path_override=os.getenv("REAL_UPSTREAM_NEWAPI_GROUP_PATH"),
        extra_login_payload_json=optional_json_env("REAL_UPSTREAM_NEWAPI_LOGIN_EXTRA_JSON"),
    )

    with SessionLocal() as db:
        clear_previous_data(db)
        db.add_all([own_source, upstream_sub2api_source, upstream_newapi_source])
        db.commit()
        db.refresh(own_source)
        db.refresh(upstream_sub2api_source)
        db.refresh(upstream_newapi_source)

        own_result = await own_sub2api_admin_collector.sync_all(db, own_source)
        sub2api_rate_count = await upstream_sub2api_collector.sync_rates(db, upstream_sub2api_source)
        newapi_rate_count = await upstream_newapi_collector.sync_rates(db, upstream_newapi_source)

        print("同步结果:")
        print(
            json.dumps(
                {
                    "own_customers": own_result,
                    "upstream_sub2api_rates": sub2api_rate_count,
                    "upstream_newapi_rates": newapi_rate_count,
                },
                ensure_ascii=False,
                indent=2,
            )
        )

        print("数据计数:")
        print_counts(db)


if __name__ == "__main__":
    asyncio.run(main())
