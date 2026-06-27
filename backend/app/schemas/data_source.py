from datetime import datetime

from pydantic import BaseModel, model_validator

from app.schemas.common import TimestampedModel

ACCOUNT_PASSWORD_AUTH_MODE = "account_password"
MANUAL_TOKEN_AUTH_MODE = "manual_token"


def _has_text(value: str | None) -> bool:
    return bool(value and value.strip())


class DataSourceBase(BaseModel):
    name: str
    source_kind: str
    platform: str
    base_url: str
    login_path_override: str | None = None
    group_path_override: str | None = None
    extra_login_payload_json: dict | None = None
    timezone: str = "Asia/Shanghai"
    is_enabled: bool = True


class DataSourceCreate(DataSourceBase):
    auth_input_mode: str = ACCOUNT_PASSWORD_AUTH_MODE
    username: str | None = None
    password: str | None = None
    manual_access_token: str | None = None
    manual_session_cookie: str | None = None
    manual_new_api_user: str | None = None

    @model_validator(mode="after")
    def validate_auth_fields(self) -> "DataSourceCreate":
        if self.auth_input_mode not in {ACCOUNT_PASSWORD_AUTH_MODE, MANUAL_TOKEN_AUTH_MODE}:
            raise ValueError("不支持的认证方式")
        if self.auth_input_mode == ACCOUNT_PASSWORD_AUTH_MODE:
            if not _has_text(self.username):
                raise ValueError("账号密码认证需要填写账号")
            if not _has_text(self.password):
                raise ValueError("账号密码认证需要填写密码")
            return self
        if self.platform == "sub2api" and not _has_text(self.manual_access_token):
            raise ValueError("sub2api 手动认证需要填写 Bearer Token")
        if self.platform == "newapi" and not _has_text(self.manual_session_cookie):
            raise ValueError("newapi 手动认证需要填写 session Cookie")
        return self


class DataSourceUpdate(BaseModel):
    name: str | None = None
    source_kind: str | None = None
    platform: str | None = None
    base_url: str | None = None
    login_path_override: str | None = None
    group_path_override: str | None = None
    extra_login_payload_json: dict | None = None
    timezone: str | None = None
    is_enabled: bool | None = None
    username: str | None = None
    password: str | None = None
    auth_input_mode: str | None = None
    manual_access_token: str | None = None
    manual_session_cookie: str | None = None
    manual_new_api_user: str | None = None

    @model_validator(mode="after")
    def validate_auth_input_mode(self) -> "DataSourceUpdate":
        if self.auth_input_mode and self.auth_input_mode not in {ACCOUNT_PASSWORD_AUTH_MODE, MANUAL_TOKEN_AUTH_MODE}:
            raise ValueError("不支持的认证方式")
        return self


class DataSourceOut(TimestampedModel):
    id: int
    name: str
    source_kind: str
    platform: str
    base_url: str
    username: str | None = None
    login_path_override: str | None
    group_path_override: str | None
    extra_login_payload_json: dict | None = None
    timezone: str
    is_enabled: bool
    health_status: str
    last_login_at: datetime | None
    last_sync_at: datetime | None
    last_error: str | None
    realtime_balance: float | None = None
    realtime_balance_unit: str | None = None
    realtime_balance_raw: float | None = None
    balance_updated_at: datetime | None = None
    balance_sync_status: str = "idle"
    balance_sync_started_at: datetime | None = None
    balance_sync_finished_at: datetime | None = None
    balance_sync_error: str | None = None
    cached: bool = False
    stale: bool = False
    status: str = "idle"
    message: str | None = None
    auth_input_mode: str = ACCOUNT_PASSWORD_AUTH_MODE
    manual_auth_configured: bool = False
    auth_mode: str | None = None


class DataSourceTestLoginResult(BaseModel):
    success: bool
    auth_mode: str | None = None
    message: str


class DataSourceBalanceOut(BaseModel):
    data_source_id: int
    realtime_balance: float | None = None
    realtime_balance_unit: str | None = None
    realtime_balance_raw: float | None = None
    balance_updated_at: datetime | None = None
    balance_sync_status: str = "idle"
    balance_sync_started_at: datetime | None = None
    balance_sync_finished_at: datetime | None = None
    balance_sync_error: str | None = None
    cached: bool = False
    stale: bool = False
    status: str = "idle"
    message: str | None = None
    health_status: str | None = None
    last_error: str | None = None
