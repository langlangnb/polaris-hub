from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.pool import PoolDbSource, PoolDispatchPolicy
from app.schemas.pool import (
    PoolDbSourceCreate,
    PoolDbSourceUpdate,
    PoolDispatchPolicyConfigBase,
    PoolDispatchPolicyConfigUpdate,
)
from app.services.credentials import CredentialCipher
from app.services.pool_db import PoolDbValidationResult, pool_db_client_factory


class PoolSourceService:
    def list_sources(self, db: Session) -> list[PoolDbSource]:
        return list(db.scalars(select(PoolDbSource).order_by(PoolDbSource.id.desc())))

    def get_source(self, db: Session, source_id: int) -> PoolDbSource | None:
        return db.get(PoolDbSource, source_id)

    def create_source(self, db: Session, payload: PoolDbSourceCreate) -> PoolDbSource:
        source = PoolDbSource(
            name=payload.name,
            platform=payload.platform,
            host=payload.host,
            port=payload.port,
            dbname=payload.dbname,
            username=payload.username,
            password_encrypted=CredentialCipher.encrypt(payload.password),
            sslmode=payload.sslmode,
            connect_timeout_seconds=payload.connect_timeout_seconds,
            is_enabled=payload.is_enabled,
        )
        db.add(source)
        db.flush()
        db.add(
            self._build_source_policy(
                source_id=source.id,
                payload=payload.default_policy,
            )
        )
        db.commit()
        db.refresh(source)
        return source

    def update_source(self, db: Session, source: PoolDbSource, payload: PoolDbSourceUpdate) -> PoolDbSource:
        data = payload.model_dump(exclude_unset=True)
        password = data.pop("password", None)
        default_policy = data.pop("default_policy", None)
        for key, value in data.items():
            setattr(source, key, value)
        if password:
            source.password_encrypted = CredentialCipher.encrypt(password)
        if default_policy is not None:
            self._apply_policy_update(
                self._get_or_create_source_policy(db, source.id),
                PoolDispatchPolicyConfigUpdate.model_validate(default_policy),
            )
        db.add(source)
        db.commit()
        db.refresh(source)
        return source

    def delete_source(self, db: Session, source: PoolDbSource) -> None:
        db.delete(source)
        db.commit()

    def test_connection(self, db: Session, source: PoolDbSource) -> PoolDbValidationResult:
        result = pool_db_client_factory.validate_source(source)
        source.last_error = None
        source.health_status = "healthy"
        db.add(source)
        db.commit()
        return result

    def get_source_policy(self, db: Session, source_id: int) -> PoolDispatchPolicy:
        return self._get_or_create_source_policy(db, source_id)

    def _get_or_create_source_policy(self, db: Session, source_id: int) -> PoolDispatchPolicy:
        policy = db.scalar(
            select(PoolDispatchPolicy).where(
                PoolDispatchPolicy.pool_db_source_id == source_id,
                PoolDispatchPolicy.pool_account_snapshot_id.is_(None),
            )
        )
        if policy is None:
            policy = self._build_source_policy(source_id=source_id, payload=None)
            db.add(policy)
            db.flush()
        return policy

    def _build_source_policy(
        self,
        *,
        source_id: int,
        payload: PoolDispatchPolicyConfigBase | None,
    ) -> PoolDispatchPolicy:
        values = (payload or PoolDispatchPolicyConfigBase()).model_dump()
        return PoolDispatchPolicy(
            pool_db_source_id=source_id,
            pool_account_snapshot_id=None,
            **values,
        )

    def _apply_policy_update(
        self,
        policy: PoolDispatchPolicy,
        payload: PoolDispatchPolicyConfigUpdate,
    ) -> None:
        for key, value in payload.model_dump(exclude_unset=True).items():
            setattr(policy, key, value)


pool_source_service = PoolSourceService()
