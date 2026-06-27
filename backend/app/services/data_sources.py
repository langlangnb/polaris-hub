from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.models.data_source import DataSource, SourceCredential
from app.models.sync_log import SyncLog
from app.schemas.data_source import (
    ACCOUNT_PASSWORD_AUTH_MODE,
    MANUAL_TOKEN_AUTH_MODE,
    DataSourceCreate,
    DataSourceUpdate,
)
from app.services.auth_session import auth_session_provider
from app.services.credentials import CredentialCipher
from app.services.source_balance import source_balance_service


class DataSourceService:
    def _latest_sync_meta_by_source(
        self,
        db: Session,
        *,
        sync_type: str,
        source_ids: list[int] | None = None,
    ) -> dict[int, dict]:
        stmt = (
            select(
                SyncLog.data_source_id,
                SyncLog.status,
                SyncLog.started_at,
                SyncLog.finished_at,
                SyncLog.error_message,
            )
            .where(
                SyncLog.data_source_id.is_not(None),
                SyncLog.sync_type == sync_type,
            )
            .order_by(SyncLog.data_source_id, desc(SyncLog.started_at), desc(SyncLog.id))
        )
        if source_ids:
            stmt = stmt.where(SyncLog.data_source_id.in_(source_ids))

        rows = db.execute(stmt).all()

        latest_meta: dict[int, dict] = {}
        for data_source_id, status, started_at, finished_at, error_message in rows:
            if data_source_id is None:
                continue
            source_id = int(data_source_id)
            if source_id in latest_meta:
                continue
            latest_meta[source_id] = {
                "balance_sync_status": status or "idle",
                "balance_sync_started_at": started_at,
                "balance_sync_finished_at": finished_at,
                "balance_sync_error": error_message,
            }
        return latest_meta

    def latest_balance_sync_meta_by_source(
        self,
        db: Session,
        source_ids: list[int] | None = None,
    ) -> dict[int, dict]:
        return self._latest_sync_meta_by_source(
            db,
            sync_type="source_balance",
            source_ids=source_ids,
        )

    def _default_auth_mode(self, platform: str) -> str:
        return "bearer" if platform == "sub2api" else "cookie_header"

    def _normalize_text(self, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    def _is_manual_auth_state(self, credential: SourceCredential | None) -> bool:
        if credential is None:
            return False
        auth_state = credential.auth_state_json or {}
        if credential.auth_mode == "bearer" and self._normalize_text(auth_state.get("access_token")):
            return True
        if credential.auth_mode == "cookie_header":
            cookies = auth_state.get("cookies") or {}
            if self._normalize_text(cookies.get("session")):
                return True
        return False

    def _resolve_auth_input_mode(self, credential: SourceCredential | None) -> str:
        if self._is_manual_auth_state(credential):
            return MANUAL_TOKEN_AUTH_MODE
        return ACCOUNT_PASSWORD_AUTH_MODE

    def _build_manual_auth_payload(
        self,
        platform: str,
        payload: DataSourceCreate | DataSourceUpdate,
    ) -> tuple[str, dict]:
        if platform == "sub2api":
            token = self._normalize_text(payload.manual_access_token)
            return "bearer", {"access_token": token}

        session_cookie = self._normalize_text(payload.manual_session_cookie)
        new_api_user = self._normalize_text(payload.manual_new_api_user)
        headers = {"New-Api-User": new_api_user} if new_api_user else {}
        return "cookie_header", {"cookies": {"session": session_cookie}, "headers": headers}

    def _apply_manual_auth(
        self,
        credential: SourceCredential,
        platform: str,
        payload: DataSourceCreate | DataSourceUpdate,
    ) -> None:
        auth_mode, auth_state = self._build_manual_auth_payload(platform, payload)
        credential.auth_mode = auth_mode
        credential.auth_state_json = auth_state
        credential.auth_expires_at = None

    def serialize_source(self, source: DataSource, *, balance_sync_meta: dict | None = None) -> dict:
        credential = source.credential
        cached_balance = source_balance_service.get_display_cached_balance(source)
        cached_balance_stale = source_balance_service.is_display_balance_stale(source) if cached_balance else False
        balance_sync_meta = balance_sync_meta or {}
        return {
            "id": source.id,
            "name": source.name,
            "source_kind": source.source_kind,
            "platform": source.platform,
            "base_url": source.base_url,
            "username": source.username,
            "login_path_override": source.login_path_override,
            "group_path_override": source.group_path_override,
            "extra_login_payload_json": source.extra_login_payload_json,
            "timezone": source.timezone,
            "is_enabled": source.is_enabled,
            "health_status": source.health_status,
            "last_login_at": source.last_login_at,
            "last_sync_at": source.last_sync_at,
            "last_error": source.last_error,
            "realtime_balance": cached_balance.amount if cached_balance else None,
            "realtime_balance_unit": cached_balance.unit if cached_balance else None,
            "realtime_balance_raw": (
                float(cached_balance.raw_value) if cached_balance and cached_balance.raw_value is not None else None
            ),
            "balance_updated_at": source.cached_balance_updated_at,
            "balance_sync_status": balance_sync_meta.get("balance_sync_status", "idle"),
            "balance_sync_started_at": balance_sync_meta.get("balance_sync_started_at"),
            "balance_sync_finished_at": balance_sync_meta.get("balance_sync_finished_at"),
            "balance_sync_error": balance_sync_meta.get("balance_sync_error"),
            "cached": cached_balance is not None,
            "stale": cached_balance_stale,
            "status": "ok" if cached_balance is not None else "idle",
            "message": None,
            "auth_input_mode": self._resolve_auth_input_mode(credential),
            "manual_auth_configured": self._is_manual_auth_state(credential),
            "auth_mode": credential.auth_mode if credential else None,
            "created_at": source.created_at,
            "updated_at": source.updated_at,
        }

    def list_sources(self, db: Session, include_credential: bool = False) -> list[DataSource]:
        stmt = select(DataSource).order_by(DataSource.id.desc())
        if include_credential:
            stmt = stmt.options(selectinload(DataSource.credential))
        return list(db.scalars(stmt))

    def list_sources_serialized(self, db: Session, include_credential: bool = False) -> list[dict]:
        sources = self.list_sources(db, include_credential=include_credential)
        balance_sync_meta_map = self.latest_balance_sync_meta_by_source(db)
        return [
            self.serialize_source(source, balance_sync_meta=balance_sync_meta_map.get(source.id))
            for source in sources
        ]

    def get_source_serialized(
        self,
        db: Session,
        source: DataSource,
    ) -> dict:
        balance_sync_meta_map = self.latest_balance_sync_meta_by_source(db, [source.id])
        return self.serialize_source(source, balance_sync_meta=balance_sync_meta_map.get(source.id))

    def list_sources_by_ids(
        self,
        db: Session,
        source_ids: list[int],
        include_credential: bool = False,
    ) -> list[DataSource]:
        if not source_ids:
            return []
        stmt = select(DataSource).where(DataSource.id.in_(source_ids)).order_by(DataSource.id.desc())
        if include_credential:
            stmt = stmt.options(selectinload(DataSource.credential))
        return list(db.scalars(stmt))

    def get_source(
        self,
        db: Session,
        source_id: int,
        include_credential: bool = False,
    ) -> DataSource | None:
        if not include_credential:
            return db.get(DataSource, source_id)
        stmt = (
            select(DataSource)
            .options(selectinload(DataSource.credential))
            .where(DataSource.id == source_id)
        )
        return db.scalar(stmt)

    def create_source(self, db: Session, payload: DataSourceCreate) -> DataSource:
        username = self._normalize_text(payload.username) or "__manual__"
        password = self._normalize_text(payload.password) or "__manual__"

        source = DataSource(
            name=payload.name,
            source_kind=payload.source_kind,
            platform=payload.platform,
            base_url=payload.base_url,
            login_path_override=payload.login_path_override,
            group_path_override=payload.group_path_override,
            timezone=payload.timezone,
            is_enabled=payload.is_enabled,
        )
        credential = SourceCredential(
            username=username,
            password_encrypted=CredentialCipher.encrypt(password),
            auth_mode=self._default_auth_mode(payload.platform),
            auth_state_json={},
            extra_login_payload_json=payload.extra_login_payload_json,
        )
        if payload.auth_input_mode == MANUAL_TOKEN_AUTH_MODE:
            self._apply_manual_auth(credential, payload.platform, payload)
        source.credential = credential

        db.add(source)
        db.commit()
        db.refresh(source)
        return source

    def update_source(self, db: Session, source: DataSource, payload: DataSourceUpdate) -> DataSource:
        data = payload.model_dump(exclude_unset=True)
        original_platform = source.platform

        for key in (
            "name",
            "source_kind",
            "platform",
            "base_url",
            "login_path_override",
            "group_path_override",
            "timezone",
            "is_enabled",
        ):
            if key in data:
                setattr(source, key, data[key])

        credential = source.credential
        if credential:
            if "username" in data and data["username"] is not None:
                normalized_username = self._normalize_text(data["username"])
                if normalized_username:
                    credential.username = normalized_username
            if "password" in data and data["password"] is not None:
                normalized_password = self._normalize_text(data["password"])
                if normalized_password:
                    credential.password_encrypted = CredentialCipher.encrypt(normalized_password)
                    credential.auth_state_json = {}
                    credential.auth_expires_at = None
            if "extra_login_payload_json" in data:
                credential.extra_login_payload_json = data["extra_login_payload_json"]
                credential.auth_state_json = {}
                credential.auth_expires_at = None
            if source.platform != original_platform:
                credential.auth_mode = self._default_auth_mode(source.platform)
                credential.auth_state_json = {}
                credential.auth_expires_at = None

            auth_input_mode = data.get("auth_input_mode")
            manual_fields_present = any(
                key in data
                for key in ("manual_access_token", "manual_session_cookie", "manual_new_api_user")
            )
            if auth_input_mode == MANUAL_TOKEN_AUTH_MODE:
                if manual_fields_present:
                    self._apply_manual_auth(credential, source.platform, payload)
                elif not self._is_manual_auth_state(credential):
                    raise ValueError("请填写手动认证参数")
            elif auth_input_mode == ACCOUNT_PASSWORD_AUTH_MODE:
                credential.auth_mode = self._default_auth_mode(source.platform)
                if manual_fields_present:
                    credential.auth_state_json = {}
                    credential.auth_expires_at = None

        db.add(source)
        db.commit()
        db.refresh(source)
        return source

    def delete_source(self, db: Session, source: DataSource) -> None:
        db.delete(source)
        db.commit()

    async def test_login(self, db: Session, source: DataSource) -> tuple[bool, str, str]:
        if self._resolve_auth_input_mode(source.credential) == MANUAL_TOKEN_AUTH_MODE:
            credential = source.credential
            auth_mode = credential.auth_mode if credential else None
            return True, auth_mode or "", "手动认证已保存"
        await auth_session_provider.refresh_auth_state(db, source)
        db.refresh(source)
        auth_mode = source.credential.auth_mode if source.credential else None
        return True, auth_mode or "", "登录成功"


data_source_service = DataSourceService()
