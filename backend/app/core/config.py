import json
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]
SQLITE_FILE_PREFIX = "sqlite:///"


def normalize_database_url(database_url: str, *, sqlite_base_dir: Path = BACKEND_DIR) -> str:
    if not database_url.startswith(SQLITE_FILE_PREFIX):
        return database_url

    path_with_query = database_url[len(SQLITE_FILE_PREFIX) :]
    raw_path, has_query, query = path_with_query.partition("?")
    if raw_path in {"", ":memory:"} or raw_path.startswith("file:"):
        return database_url

    path = Path(raw_path)
    if path.is_absolute():
        normalized_path = path
    else:
        normalized_path = (sqlite_base_dir / path).resolve()

    normalized_url = f"{SQLITE_FILE_PREFIX}{normalized_path.as_posix()}"
    if has_query:
        return f"{normalized_url}?{query}"
    return normalized_url


def sqlite_database_path_from_url(database_url: str) -> Path | None:
    normalized_url = normalize_database_url(database_url)
    if not normalized_url.startswith(SQLITE_FILE_PREFIX):
        return None

    raw_path = normalized_url[len(SQLITE_FILE_PREFIX) :].split("?", 1)[0]
    if raw_path in {"", ":memory:"} or raw_path.startswith("file:"):
        return None
    return Path(raw_path)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    app_name: str = "Sub2API 管理系统"
    app_version: str = "0.1.0"
    api_prefix: str = "/api"
    admin_username: str = "admin"
    admin_password: str = "ChangeMe123!"
    secret_key: str = "replace-this-secret-key"
    encryption_key: str = "replace-this-encryption-key"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 720
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/sub2api_management"
    )
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    cors_origin_regex: str | None = r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"
    timezone: str = "Asia/Shanghai"
    webhook_timeout_seconds: int = 10
    scheduler_enabled: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def normalize_cors_origins(cls, value: object) -> object:
        if not isinstance(value, str):
            return value

        raw_value = value.strip()
        if not raw_value:
            return []
        if raw_value.startswith("["):
            return json.loads(raw_value)
        return [item.strip() for item in raw_value.split(",") if item.strip()]

    @field_validator("cors_origin_regex", mode="before")
    @classmethod
    def strip_optional_string_values(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        stripped = value.strip()
        return stripped or None

    @field_validator("scheduler_enabled", mode="before")
    @classmethod
    def normalize_scheduler_enabled(cls, value: object) -> object:
        if not isinstance(value, str):
            return value

        stripped = value.strip().lower()
        if stripped == "":
            return True
        if stripped in {"1", "true", "yes", "on"}:
            return True
        if stripped in {"0", "false", "no", "off"}:
            return False
        return value

    @property
    def resolved_database_url(self) -> str:
        return normalize_database_url(self.database_url)

    @property
    def sqlite_database_path(self) -> Path | None:
        return sqlite_database_path_from_url(self.database_url)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
