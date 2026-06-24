from sqlalchemy.exc import OperationalError

from app.services.pool_db import PoolDbClientFactory


def test_pool_db_operational_error_messages_are_human_readable() -> None:
    factory = PoolDbClientFactory()

    error = OperationalError(
        "select 1",
        {},
        Exception('connection to server failed: FATAL:  no pg_hba.conf entry for host "1.1.1.1", user "postgres", database "sub2api", no encryption'),
    )
    assert "来源 IP 未被 PostgreSQL 放行" in factory._format_operational_error(error)

    timeout_error = OperationalError("select 1", {}, Exception("timeout expired"))
    assert "连接远端 PostgreSQL 超时" in factory._format_operational_error(timeout_error)

    ssl_error = OperationalError("select 1", {}, Exception("server does not support SSL, but SSL was required"))
    assert "不支持 SSL" in factory._format_operational_error(ssl_error)
