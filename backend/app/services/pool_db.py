from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.models.pool import PoolDbSource
from app.services.credentials import CredentialCipher


REQUIRED_TABLE_COLUMNS: dict[str, list[str]] = {
    "accounts": [
        "id",
        "name",
        "platform",
        "type",
        "status",
        "schedulable",
        "rate_multiplier",
        "priority",
        "concurrency",
        "load_factor",
        "last_used_at",
        "expires_at",
        "rate_limited_at",
        "rate_limit_reset_at",
        "overload_until",
        "temp_unschedulable_until",
        "temp_unschedulable_reason",
        "error_message",
        "deleted_at",
    ],
    "usage_logs": [
        "account_id",
        "actual_cost",
        "first_token_ms",
        "duration_ms",
        "created_at",
        "model",
        "request_id",
    ],
    "groups": [
        "id",
        "name",
        "deleted_at",
    ],
    "account_groups": [
        "account_id",
        "group_id",
    ],
}


class PoolDbError(RuntimeError):
    pass


@dataclass
class PoolDbValidationResult:
    checked_tables: list[str]
    checked_columns: dict[str, list[str]]


@lru_cache
def detect_postgres_driver() -> str:
    try:
        import psycopg  # noqa: F401

        return "postgresql+psycopg"
    except ModuleNotFoundError:
        try:
            import psycopg2  # noqa: F401

            return "postgresql+psycopg2"
        except ModuleNotFoundError as exc:
            raise PoolDbError("当前环境缺少 PostgreSQL 驱动，请安装 psycopg 或 psycopg2") from exc


def build_pool_db_url(
    *,
    host: str,
    port: int,
    dbname: str,
    username: str,
    password: str,
    sslmode: str,
    connect_timeout_seconds: int,
) -> str:
    return (
        f"{detect_postgres_driver()}://"
        f"{username}:{password}@{host}:{port}/{dbname}"
        f"?sslmode={sslmode}&connect_timeout={connect_timeout_seconds}"
    )


class PoolDbClientFactory:
    def create_engine(self, source: PoolDbSource) -> Engine:
        password = CredentialCipher.decrypt(source.password_encrypted)
        url = build_pool_db_url(
            host=source.host,
            port=source.port,
            dbname=source.dbname,
            username=source.username,
            password=password,
            sslmode=source.sslmode,
            connect_timeout_seconds=source.connect_timeout_seconds,
        )
        return create_engine(url, future=True, pool_pre_ping=True)

    @contextmanager
    def connect(self, source: PoolDbSource):
        engine = self.create_engine(source)
        connection = None
        try:
            connection = engine.connect()
            yield connection
        except OperationalError as exc:
            raise PoolDbError(self._format_operational_error(exc)) from exc
        except SQLAlchemyError as exc:
            raise PoolDbError(str(exc)) from exc
        finally:
            if connection is not None:
                connection.close()
            engine.dispose()

    def validate_source(self, source: PoolDbSource) -> PoolDbValidationResult:
        with self.connect(source) as connection:
            table_rows = connection.execute(
                text(
                    """
                    select table_name
                    from information_schema.tables
                    where table_schema = 'public'
                    and table_name = any(:table_names)
                    order by table_name
                    """
                ),
                {"table_names": list(REQUIRED_TABLE_COLUMNS.keys())},
            ).all()
            found_tables = [row[0] for row in table_rows]
            missing_tables = sorted(set(REQUIRED_TABLE_COLUMNS) - set(found_tables))
            if missing_tables:
                raise PoolDbError(f"缺少必需表: {', '.join(missing_tables)}")

            column_rows = connection.execute(
                text(
                    """
                    select table_name, column_name
                    from information_schema.columns
                    where table_schema = 'public'
                    and table_name = any(:table_names)
                    order by table_name, ordinal_position
                    """
                ),
                {"table_names": list(REQUIRED_TABLE_COLUMNS.keys())},
            ).all()
            columns_by_table: dict[str, list[str]] = {}
            for table_name, column_name in column_rows:
                columns_by_table.setdefault(table_name, []).append(column_name)

            for table_name, required_columns in REQUIRED_TABLE_COLUMNS.items():
                actual_columns = columns_by_table.get(table_name, [])
                missing_columns = [column for column in required_columns if column not in actual_columns]
                if missing_columns:
                    raise PoolDbError(f"{table_name} 缺少字段: {', '.join(missing_columns)}")

            return PoolDbValidationResult(
                checked_tables=found_tables,
                checked_columns=columns_by_table,
            )

    def _format_operational_error(self, exc: OperationalError) -> str:
        message = str(exc.orig if hasattr(exc, "orig") else exc)
        lowered = message.lower()
        if "no pg_hba.conf entry" in lowered:
            return "来源 IP 未被 PostgreSQL 放行，请检查 pg_hba.conf 与监听策略"
        if "timeout expired" in lowered:
            return "连接远端 PostgreSQL 超时，请检查目标地址、端口和防火墙"
        if "server does not support ssl" in lowered:
            return "目标 PostgreSQL 不支持 SSL，请把 sslmode 设置为 disable"
        if "password authentication failed" in lowered:
            return "远端 PostgreSQL 用户名或密码错误"
        return message


pool_db_client_factory = PoolDbClientFactory()
