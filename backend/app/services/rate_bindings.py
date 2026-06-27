from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.models.group_rate import GroupRateSnapshot
from app.models.pool import PoolAccountSnapshot, PoolDbSource, PoolDispatchEvent, PoolRateBinding
from app.schemas.pool import PoolRateBindingCreate, PoolRateBindingUpdate
from app.services.pool_dispatch import pool_dispatch_service


class RateBindingService:
    def list_bindings(self, db: Session) -> list[PoolRateBinding]:
        return list(db.scalars(select(PoolRateBinding).order_by(PoolRateBinding.id.desc())))

    def get_binding(self, db: Session, binding_id: int) -> PoolRateBinding | None:
        return db.get(PoolRateBinding, binding_id)

    def create_binding(self, db: Session, payload: PoolRateBindingCreate) -> PoolRateBinding:
        self._validate_binding_target(db, payload.pool_db_source_id, payload.pool_account_snapshot_id)
        binding = PoolRateBinding(
            upstream_data_source_id=payload.upstream_data_source_id,
            upstream_group_key=payload.upstream_group_key.strip(),
            upstream_group_external_id=self._normalize_text(payload.upstream_group_external_id),
            upstream_group_name=payload.upstream_group_name.strip(),
            upstream_group_desc=self._normalize_text(payload.upstream_group_desc),
            upstream_platform_name=self._normalize_text(payload.upstream_platform_name),
            pool_db_source_id=payload.pool_db_source_id,
            pool_account_snapshot_id=payload.pool_account_snapshot_id,
            multiplier_factor=self._normalize_factor(payload.multiplier_factor),
            is_enabled=payload.is_enabled,
        )
        db.add(binding)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("该号池账号已经存在倍率绑定，请直接编辑现有绑定") from exc
        db.refresh(binding)
        return binding

    def update_binding(self, db: Session, binding: PoolRateBinding, payload: PoolRateBindingUpdate) -> PoolRateBinding:
        data = payload.model_dump(exclude_unset=True)
        next_pool_source_id = data.get("pool_db_source_id", binding.pool_db_source_id)
        next_account_snapshot_id = data.get("pool_account_snapshot_id", binding.pool_account_snapshot_id)
        self._validate_binding_target(db, next_pool_source_id, next_account_snapshot_id)
        for key, value in data.items():
            if key == "multiplier_factor" and value is not None:
                setattr(binding, key, self._normalize_factor(value))
                continue
            if key in {"upstream_group_external_id", "upstream_group_desc", "upstream_platform_name"}:
                setattr(binding, key, self._normalize_text(value))
                continue
            if isinstance(value, str):
                setattr(binding, key, value.strip())
                continue
            setattr(binding, key, value)
        db.add(binding)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ValueError("该号池账号已经存在倍率绑定，请直接编辑现有绑定") from exc
        db.refresh(binding)
        return binding

    def delete_binding(self, db: Session, binding: PoolRateBinding) -> None:
        db.delete(binding)
        db.commit()

    def apply_binding(
        self,
        db: Session,
        binding: PoolRateBinding,
        *,
        actor: str = "system",
        reason: str | None = "binding_apply",
    ) -> PoolRateBinding:
        upstream_rate = self._resolve_current_upstream_rate(db, binding)
        if upstream_rate is None:
            binding.last_error = "未找到匹配的上游分组倍率快照"
            db.add(binding)
            db.commit()
            db.refresh(binding)
            return binding

        pool_source = db.get(PoolDbSource, binding.pool_db_source_id)
        account = db.get(PoolAccountSnapshot, binding.pool_account_snapshot_id)
        upstream_source = db.get(DataSource, binding.upstream_data_source_id)
        if pool_source is None or account is None:
            binding.last_error = "绑定目标号池或账号不存在"
            db.add(binding)
            db.commit()
            db.refresh(binding)
            return binding
        if int(account.pool_db_source_id) != int(binding.pool_db_source_id):
            binding.last_error = "绑定目标账号与号池来源不匹配"
            db.add(binding)
            db.commit()
            db.refresh(binding)
            return binding

        target_rate = self._normalize_factor(upstream_rate * float(binding.multiplier_factor or 1))
        before_value = {"rate_multiplier": float(account.rate_multiplier)}

        try:
            pool_dispatch_service.update_rate_multiplier(
                db,
                account,
                pool_source,
                rate_multiplier=target_rate,
                actor=actor,
                reason=reason,
                event_type="binding_rate_multiplier_update",
            )
        except Exception as exc:  # noqa: BLE001
            binding.last_error = str(exc)
            db.add(binding)
            self._record_binding_event(
                db,
                binding=binding,
                event_type="binding_apply",
                status="failed",
                actor=actor,
                reason=reason,
                before_value_json=before_value,
                after_value_json={"target_rate": target_rate},
                payload_json={
                    "upstream_rate": upstream_rate,
                    "multiplier_factor": float(binding.multiplier_factor or 1),
                    "error": str(exc),
                },
            )
            db.commit()
            raise

        now = datetime.now(timezone.utc)
        binding.last_applied_rate = Decimal(str(target_rate))
        binding.last_applied_at = now
        binding.last_error = None
        db.add(binding)
        self._record_binding_event(
            db,
            binding=binding,
            event_type="binding_apply",
            status="success",
            actor=actor,
            reason=reason,
            before_value_json=before_value,
            after_value_json={"rate_multiplier": target_rate},
            payload_json={
                "upstream_rate": upstream_rate,
                "multiplier_factor": float(binding.multiplier_factor or 1),
                "upstream_source_name": upstream_source.name if upstream_source else None,
            },
        )
        db.commit()
        db.refresh(binding)
        return binding

    def apply_bindings_for_source(self, db: Session, upstream_source_id: int, *, actor: str = "system") -> dict:
        bindings = list(
            db.scalars(
                select(PoolRateBinding).where(
                    PoolRateBinding.upstream_data_source_id == upstream_source_id,
                    PoolRateBinding.is_enabled.is_(True),
                )
            )
        )
        applied = 0
        failed = 0
        for binding in bindings:
            try:
                binding = self.apply_binding(db, binding, actor=actor, reason="group_rate_sync")
            except Exception:  # noqa: BLE001
                failed += 1
                db.rollback()
                continue
            if binding.last_error is None:
                applied += 1
            else:
                failed += 1
        return {"applied": applied, "failed": failed, "total": len(bindings)}

    def apply_binding_now(self, db: Session, binding: PoolRateBinding, *, actor: str = "system") -> PoolRateBinding:
        return self.apply_binding(db, binding, actor=actor, reason="manual_binding_apply")

    def describe_binding(self, db: Session, binding: PoolRateBinding) -> dict:
        upstream_source = db.get(DataSource, binding.upstream_data_source_id)
        pool_source = db.get(PoolDbSource, binding.pool_db_source_id)
        account = db.get(PoolAccountSnapshot, binding.pool_account_snapshot_id)
        current_rate = self._resolve_current_upstream_rate(db, binding)
        target_rate = (
            self._normalize_factor(current_rate * float(binding.multiplier_factor or 1))
            if current_rate is not None
            else None
        )
        return {
            "id": binding.id,
            "upstream_data_source_id": binding.upstream_data_source_id,
            "upstream_source_name": upstream_source.name if upstream_source else None,
            "upstream_group_key": binding.upstream_group_key,
            "upstream_group_external_id": binding.upstream_group_external_id,
            "upstream_group_name": binding.upstream_group_name,
            "upstream_group_desc": binding.upstream_group_desc,
            "upstream_platform_name": binding.upstream_platform_name,
            "pool_db_source_id": binding.pool_db_source_id,
            "pool_source_name": pool_source.name if pool_source else None,
            "pool_account_snapshot_id": binding.pool_account_snapshot_id,
            "pool_account_name": account.name if account else None,
            "multiplier_factor": float(binding.multiplier_factor),
            "is_enabled": binding.is_enabled,
            "current_group_rate": current_rate,
            "target_rate": target_rate,
            "last_applied_rate": float(binding.last_applied_rate) if binding.last_applied_rate is not None else None,
            "last_applied_at": binding.last_applied_at,
            "last_error": binding.last_error,
            "created_at": binding.created_at,
            "updated_at": binding.updated_at,
        }

    def _resolve_current_upstream_rate(self, db: Session, binding: PoolRateBinding) -> float | None:
        conditions = [
            GroupRateSnapshot.data_source_id == binding.upstream_data_source_id,
            or_(GroupRateSnapshot.status.is_(None), GroupRateSnapshot.status != "removed"),
        ]
        if binding.upstream_group_external_id:
            conditions.append(GroupRateSnapshot.group_external_id == binding.upstream_group_external_id)
        else:
            conditions.append(GroupRateSnapshot.group_name == binding.upstream_group_name)
        snapshot = db.scalar(
            select(GroupRateSnapshot)
            .where(*conditions)
            .order_by(GroupRateSnapshot.captured_at.desc(), GroupRateSnapshot.id.desc())
        )
        if snapshot is None:
            return None
        try:
            return float(snapshot.rate_multiplier)
        except (TypeError, ValueError, InvalidOperation):
            return None

    def _record_binding_event(
        self,
        db: Session,
        *,
        binding: PoolRateBinding,
        event_type: str,
        status: str,
        actor: str | None,
        reason: str | None,
        before_value_json: dict | None,
        after_value_json: dict | None,
        payload_json: dict | None,
    ) -> None:
        db.add(
            PoolDispatchEvent(
                pool_db_source_id=binding.pool_db_source_id,
                pool_account_snapshot_id=binding.pool_account_snapshot_id,
                event_type=event_type,
                status=status,
                actor=actor,
                reason=reason,
                before_value_json=before_value_json,
                after_value_json=after_value_json,
                payload_json=payload_json,
                happened_at=datetime.now(timezone.utc),
            )
        )

    def _normalize_factor(self, value: float | int | str) -> float:
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return 1.0
        return max(numeric, 0.0)

    def _normalize_text(self, value: str | None) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    def _validate_binding_target(
        self,
        db: Session,
        pool_db_source_id: int,
        pool_account_snapshot_id: int,
    ) -> None:
        account = db.get(PoolAccountSnapshot, pool_account_snapshot_id)
        if account is None:
            raise ValueError("目标号池账号不存在")
        if int(account.pool_db_source_id) != int(pool_db_source_id):
            raise ValueError("目标账号与目标号池来源不匹配，请刷新页面后重试")


rate_binding_service = RateBindingService()
