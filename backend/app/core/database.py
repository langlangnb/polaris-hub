from collections.abc import Generator

import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.core.config import settings


engine_kwargs: dict = {"future": True, "pool_pre_ping": True}
database_url = settings.resolved_database_url

if database_url.startswith("sqlite"):
    engine_kwargs["connect_args"] = {
        "check_same_thread": False,
        "timeout": 60,
    }
    engine_kwargs["poolclass"] = NullPool

engine = create_engine(database_url, **engine_kwargs)

if database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def configure_sqlite_connection(dbapi_connection: sqlite3.Connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=60000")
        finally:
            cursor.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
