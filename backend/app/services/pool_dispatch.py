from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from math import isfinite

from sqlalchemy import RowMapping, delete, desc, func, or_, select, text
from sqlalchemy.orm import Session

from app.models.alert import AlertEvent, AlertRule
from app.models.pool import (
    PoolAccountMetricSnapshot,
    PoolAccountSnapshot,
    PoolDbSource,
    PoolDispatchEvent,
    PoolDispatchPolicy,
    PoolRankingSnapshot,
)
from app.models.sync_log import SyncLog
from app.schemas.pool import PoolAccountRecentUsage
from app.services.pool_db import PoolDbError, pool_db_client_factory
from app.utils.time import parse_datetime


AUTO_CIRCUIT_REASON = "managed-by-sub2api-admin:auto-circuit:first_token_ms>=50000"
DISPATCH_META_KEY = "_dispatch_meta"
MAX_REMOTE_PRIORITY = 9999
DEFAULT_SPEED_WEIGHT = 30.0
DEFAULT_STABILITY_WEIGHT = 25.0
DEFAULT_CAPACITY_WEIGHT = 20.0
DEFAULT_COST_WEIGHT = 10.0
DEFAULT_PRIORITY_WEIGHT = 10.0
DEFAULT_MATURITY_WEIGHT = 5.0
DEFAULT_MANUAL_WEIGHT_BIAS = 1.0
DISPATCH_STATUS_FACTORS = {
    "healthy": 1.0,
    "tight": 0.85,
    "warning": 0.6,
    "expired": 0.0,
    "circuit_open": 0.35,
    "rate_limited": 0.0,
    "overloaded": 0.0,
    "manual_disabled": 0.0,
}
RANKING_WINDOW_HOURS = (1, 3, 6, 24)


@dataclass
class PoolSyncResult:
    accounts_count: int
    refreshed_metric_account_ids: list[int]


@dataclass(frozen=True)
class EffectiveDispatchPolicy:
    auto_circuit_enabled: bool = True
    recover_after_minutes: int = 10
    slow_alert_threshold_ms: int = 20000
    slow_alert_count_threshold: int = 4
    circuit_threshold_ms: int = 50000
    speed_weight: float = DEFAULT_SPEED_WEIGHT
    stability_weight: float = DEFAULT_STABILITY_WEIGHT
    capacity_weight: float = DEFAULT_CAPACITY_WEIGHT
    cost_weight: float = DEFAULT_COST_WEIGHT
    priority_weight: float = DEFAULT_PRIORITY_WEIGHT
    maturity_weight: float = DEFAULT_MATURITY_WEIGHT
    manual_weight_bias: float = DEFAULT_MANUAL_WEIGHT_BIAS
    is_weight_override_enabled: bool = False


@dataclass(frozen=True)
class DispatchScoreBreakdown:
    speed_score: float
    stability_score: float
    capacity_score: float
    cost_score: float
    priority_score: float
    maturity_score: float
    dispatch_score: float
    dispatch_weight: float
    is_dispatch_eligible: bool
    dispatch_block_reason: str | None


class PoolDispatchService:
    def sync_source(
        self,
        db: Session,
        source: PoolDbSource,
        *,
        refresh_metrics: bool = True,
    ) -> PoolSyncResult:
        log = SyncLog(
            data_source_id=None,
            sync_type="pool_db_sync",
            status="running",
            started_at=datetime.now(timezone.utc),
            request_meta_json={"pool_db_source_id": source.id, "source_name": source.name},
        )
        db.add(log)
        db.commit()
        db.refresh(log)

        try:
            validation = pool_db_client_factory.validate_source(source)
            source.last_connected_at = datetime.now(timezone.utc)
            remote_rows = self._fetch_remote_accounts(source)
            refreshed_ids = self._upsert_account_snapshots(db, source, remote_rows)
            if refresh_metrics:
                self._refresh_account_metrics(db, source, refreshed_ids)
                self._evaluate_slow_alerts(db, source, refreshed_ids)
                self._run_auto_circuit(db, source, refreshed_ids)
            else:
                db.commit()
            source.last_sync_at = datetime.now(timezone.utc)
            source.health_status = "healthy"
            source.last_error = None
            log.status = "success"
            log.finished_at = datetime.now(timezone.utc)
            log.response_meta_json = {
                "pool_db_source_id": source.id,
                "accounts_count": len(remote_rows),
                "refreshed_metric_account_ids": refreshed_ids if refresh_metrics else [],
                "metrics_refreshed": refresh_metrics,
                "checked_tables": validation.checked_tables,
            }
            db.add(source)
            db.add(log)
            db.commit()
            return PoolSyncResult(accounts_count=len(remote_rows), refreshed_metric_account_ids=refreshed_ids)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            tracked = db.get(PoolDbSource, source.id)
            tracked_log = db.get(SyncLog, log.id)
            if tracked is not None:
                tracked.health_status = "error"
                tracked.last_error = str(exc)
                db.add(tracked)
            if tracked_log is not None:
                tracked_log.status = "failed"
                tracked_log.finished_at = datetime.now(timezone.utc)
                tracked_log.error_message = str(exc)
                tracked_log.response_meta_json = {"pool_db_source_id": source.id}
                db.add(tracked_log)
            db.commit()
            raise

    def refresh_metrics_only(self, db: Session, source: PoolDbSource) -> list[int]:
        snapshots = list(
            db.scalars(
                select(PoolAccountSnapshot.id).where(PoolAccountSnapshot.pool_db_source_id == source.id)
            )
        )
        if not snapshots:
            return []
        self._repair_legacy_auto_circuit_snapshots(db, source, snapshot_ids=snapshots)
        self._refresh_account_metrics(db, source, snapshots)
        self._evaluate_slow_alerts(db, source, snapshots)
        self._run_auto_circuit(db, source, snapshots)
        source.last_sync_at = datetime.now(timezone.utc)
        source.health_status = "healthy"
        source.last_error = None
        db.add(source)
        db.commit()
        return snapshots

    def run_auto_recover(self, db: Session, source: PoolDbSource) -> int:
        now = datetime.now(timezone.utc)
        recovered = 0
        candidates = list(
            db.scalars(
                select(PoolAccountSnapshot).where(
                    PoolAccountSnapshot.pool_db_source_id == source.id,
                    PoolAccountSnapshot.raw_payload_json.is_not(None),
                )
            )
        )
        for snapshot in candidates:
            if self._priority_penalty_level(snapshot) <= 0:
                continue
            until = self._priority_recover_at_datetime(snapshot)
            if until is None or until > now:
                continue
            if self._has_recent_circuit_hit(source, snapshot.remote_account_id, since=until):
                continue
            before_payload = self._snapshot_dispatch_state(snapshot)
            source_policy = self._resolve_source_policy(db, source.id)
            policy = self._resolve_policy(db, source.id, snapshot.id, source_policy)
            self._apply_priority_recover_step(
                db,
                source,
                snapshot,
                now=now,
                recover_after_minutes=int(policy.recover_after_minutes or 10),
            )
            snapshot.synced_at = now
            db.add(snapshot)
            self._record_dispatch_event(
                db,
                source=source,
                snapshot=snapshot,
                event_type="auto_recover",
                actor="system",
                reason="自动回调到期",
                before_value_json=before_payload,
                after_value_json=self._snapshot_dispatch_state(snapshot),
            )
            recovered += 1
        if recovered:
            db.commit()
        return recovered

    def update_dispatch_toggle(
        self,
        db: Session,
        snapshot: PoolAccountSnapshot,
        source: PoolDbSource,
        *,
        schedulable: bool,
        actor: str,
        reason: str | None,
    ) -> PoolAccountSnapshot:
        before_payload = self._snapshot_dispatch_state(snapshot)
        self._write_remote_schedulable_state(
            source,
            snapshot.remote_account_id,
            schedulable=schedulable,
        )
        snapshot.schedulable = schedulable
        snapshot.temp_unschedulable_until = None
        snapshot.temp_unschedulable_reason = None
        snapshot.synced_at = datetime.now(timezone.utc)
        self.refresh_account_scoring(db, snapshot, source)
        db.add(snapshot)
        self._record_dispatch_event(
            db,
            source=source,
            snapshot=snapshot,
            event_type="manual_dispatch_toggle",
            actor=actor,
            reason=reason,
            before_value_json=before_payload,
            after_value_json=self._snapshot_dispatch_state(snapshot),
        )
        db.commit()
        db.refresh(snapshot)
        return snapshot

    def update_rate_multiplier(
        self,
        db: Session,
        snapshot: PoolAccountSnapshot,
        source: PoolDbSource,
        *,
        rate_multiplier: float,
        actor: str,
        reason: str | None,
        event_type: str = "manual_rate_multiplier_update",
    ) -> PoolAccountSnapshot:
        before_payload = {"rate_multiplier": float(snapshot.rate_multiplier)}
        self._write_remote_rate_multiplier(source, snapshot.remote_account_id, rate_multiplier=rate_multiplier)
        snapshot.rate_multiplier = Decimal(str(rate_multiplier))
        snapshot.synced_at = datetime.now(timezone.utc)
        self.refresh_account_scoring(db, snapshot, source)
        db.add(snapshot)
        self._record_dispatch_event(
            db,
            source=source,
            snapshot=snapshot,
            event_type=event_type,
            actor=actor,
            reason=reason,
            before_value_json=before_payload,
            after_value_json={"rate_multiplier": rate_multiplier},
        )
        db.commit()
        db.refresh(snapshot)
        return snapshot

    def manual_recover(
        self,
        db: Session,
        snapshot: PoolAccountSnapshot,
        source: PoolDbSource,
        *,
        actor: str,
        reason: str | None,
    ) -> PoolAccountSnapshot:
        before_payload = self._snapshot_dispatch_state(snapshot)
        target_priority = self._resolve_base_priority(snapshot)
        self._write_remote_dispatch_state(
            source,
            snapshot.remote_account_id,
            priority=target_priority,
        )
        snapshot.priority = target_priority
        self._clear_auto_circuit_marker(source, snapshot)
        self._set_dispatch_meta(
            snapshot,
            {
                **self._get_dispatch_meta(snapshot),
                "base_priority": target_priority,
                "priority_penalty_level": 0,
                "priority_penalty_value": 0,
                "priority_recover_at": None,
                "last_auto_degraded_at": None,
                "last_auto_recovered_at": datetime.now(timezone.utc),
            },
        )
        snapshot.synced_at = datetime.now(timezone.utc)
        self.refresh_account_scoring(db, snapshot, source)
        db.add(snapshot)
        self._record_dispatch_event(
            db,
            source=source,
            snapshot=snapshot,
            event_type="manual_recover",
            actor=actor,
            reason=reason,
            before_value_json=before_payload,
            after_value_json=self._snapshot_dispatch_state(snapshot),
        )
        db.commit()
        db.refresh(snapshot)
        return snapshot

    def list_recent_usage(self, source: PoolDbSource, remote_account_id: int) -> list[PoolAccountRecentUsage]:
        with pool_db_client_factory.connect(source) as connection:
            rows = connection.execute(
                text(
                    """
                    select created_at, first_token_ms, duration_ms, actual_cost, model, request_id
                    from usage_logs
                    where account_id = :account_id
                      and first_token_ms is not null
                    order by created_at desc
                    limit 10
                    """
                ),
                {"account_id": remote_account_id},
            ).mappings()
            return [
                PoolAccountRecentUsage(
                    created_at=self._ensure_aware(row["created_at"]),
                    first_token_ms=int(row["first_token_ms"]),
                    duration_ms=int(row["duration_ms"]) if row["duration_ms"] is not None else None,
                    actual_cost=float(row["actual_cost"] or 0),
                    model=row["model"],
                    request_id=row["request_id"],
                )
                for row in rows
            ]

    def load_recent_usage_from_metric(
        self,
        metric: PoolAccountMetricSnapshot | None,
    ) -> list[PoolAccountRecentUsage]:
        if metric is None or not metric.recent_usage_json:
            return []
        results: list[PoolAccountRecentUsage] = []
        for item in metric.recent_usage_json:
            if not isinstance(item, dict):
                continue
            created_at = parse_datetime(item.get("created_at"))
            first_token_ms = item.get("first_token_ms")
            if created_at is None or first_token_ms is None:
                continue
            results.append(
                PoolAccountRecentUsage(
                    created_at=created_at,
                    first_token_ms=int(first_token_ms),
                    duration_ms=int(item["duration_ms"]) if item.get("duration_ms") is not None else None,
                    actual_cost=float(item.get("actual_cost") or 0),
                    model=item.get("model"),
                    request_id=item.get("request_id"),
                )
            )
        return results

    def _fetch_remote_accounts(self, source: PoolDbSource) -> list[dict]:
        with pool_db_client_factory.connect(source) as connection:
            rows = connection.execute(
                text(
                    """
                    select
                      a.id,
                      a.name,
                      a.platform,
                      a.type,
                      a.status,
                      a.schedulable,
                      a.rate_multiplier,
                      a.priority,
                      a.concurrency,
                      a.load_factor,
                      a.last_used_at,
                      a.expires_at,
                      a.rate_limited_at,
                      a.rate_limit_reset_at,
                      a.overload_until,
                      a.temp_unschedulable_until,
                      a.temp_unschedulable_reason,
                      a.error_message,
                      coalesce(
                        json_agg(g.name order by g.name) filter (where g.name is not null),
                        '[]'::json
                      ) as group_names_json
                    from accounts a
                    left join account_groups ag on ag.account_id = a.id
                    left join groups g on g.id = ag.group_id and g.deleted_at is null
                    where a.deleted_at is null
                    group by a.id
                    order by a.id
                    """
                )
            ).mappings()
            return [dict(row) for row in rows]

    def _query_recent_usage_rows(
        self,
        connection,
        remote_account_ids: list[int],
    ) -> dict[int, list[dict]]:
        if not remote_account_ids:
            return {}
        rows = connection.execute(
            text(
                """
                with ranked_usage as (
                  select
                    account_id,
                    created_at,
                    first_token_ms,
                    duration_ms,
                    actual_cost,
                    model,
                    request_id,
                    row_number() over (
                      partition by account_id
                      order by created_at desc
                    ) as rn
                  from usage_logs
                  where account_id = any(:account_ids)
                    and first_token_ms is not null
                )
                select
                  account_id,
                  created_at,
                  first_token_ms,
                  duration_ms,
                  actual_cost,
                  model,
                  request_id
                from ranked_usage
                where rn <= 10
                order by account_id, created_at desc
                """
            ),
            {"account_ids": remote_account_ids},
        ).mappings()
        grouped: dict[int, list[dict]] = {}
        for row in rows:
            grouped.setdefault(int(row["account_id"]), []).append(dict(row))
        return grouped

    def _query_usage_cost_stats(
        self,
        connection,
        remote_account_ids: list[int],
    ) -> dict[int, dict]:
        if not remote_account_ids:
            return {}
        rows = connection.execute(
            text(
                """
                select
                  account_id,
                  count(*) filter (
                    where created_at >= now() - interval '1 day'
                  ) as usage_count_1d,
                  coalesce(
                    sum(actual_cost) filter (
                      where created_at >= now() - interval '1 day'
                    ),
                    0
                  ) as actual_cost_1d,
                  coalesce(
                    sum(actual_cost) filter (
                      where created_at >= now() - interval '7 day'
                    ),
                    0
                  ) as actual_cost_7d
                from usage_logs
                where account_id = any(:account_ids)
                group by account_id
                """
            ),
            {"account_ids": remote_account_ids},
        ).mappings()
        return {int(row["account_id"]): dict(row) for row in rows}

    def _query_window_usage_rows(
        self,
        connection,
        remote_account_ids: list[int],
        window_hours: int,
    ) -> dict[int, list[dict]]:
        if not remote_account_ids:
            return {}
        rows = connection.execute(
            text(
                """
                with ranked_usage as (
                  select
                    account_id,
                    created_at,
                    first_token_ms,
                    row_number() over (
                      partition by account_id
                      order by created_at desc
                    ) as rn
                  from usage_logs
                  where account_id = any(:account_ids)
                    and first_token_ms is not null
                    and created_at >= now() - (:window_hours * interval '1 hour')
                )
                select account_id, created_at, first_token_ms
                from ranked_usage
                where rn <= 10
                order by account_id, created_at desc
                """
            ),
            {"account_ids": remote_account_ids, "window_hours": window_hours},
        ).mappings()
        grouped: dict[int, list[dict]] = {}
        for row in rows:
            grouped.setdefault(int(row["account_id"]), []).append(dict(row))
        return grouped

    def _build_recent_usage_payload(self, rows: list[dict]) -> list[dict]:
        payload: list[dict] = []
        for row in rows:
            payload.append(
                {
                    "created_at": self._ensure_aware(row["created_at"]).isoformat()
                    if row.get("created_at") is not None
                    else None,
                    "first_token_ms": int(row["first_token_ms"]) if row.get("first_token_ms") is not None else None,
                    "duration_ms": int(row["duration_ms"]) if row.get("duration_ms") is not None else None,
                    "actual_cost": float(row.get("actual_cost") or 0),
                    "model": row.get("model"),
                    "request_id": row.get("request_id"),
                }
            )
        return payload

    def _refresh_ranking_snapshots(
        self,
        db: Session,
        source: PoolDbSource,
        snapshots: list[PoolAccountSnapshot],
        connection,
    ) -> None:
        if not snapshots:
            return

        snapshot_by_remote_id = {snapshot.remote_account_id: snapshot for snapshot in snapshots}
        existing_rows = list(
            db.scalars(
                select(PoolRankingSnapshot).where(
                    PoolRankingSnapshot.pool_account_snapshot_id.in_([snapshot.id for snapshot in snapshots])
                )
            )
        )
        existing_by_key = {
            (row.pool_account_snapshot_id, row.window_hours): row
            for row in existing_rows
        }

        remote_account_ids = list(snapshot_by_remote_id.keys())
        captured_at = datetime.now(timezone.utc)

        for window_hours in RANKING_WINDOW_HOURS:
            grouped_rows = self._query_window_usage_rows(connection, remote_account_ids, window_hours)
            for snapshot in snapshots:
                ranking = existing_by_key.get((snapshot.id, window_hours))
                if ranking is None:
                    ranking = PoolRankingSnapshot(
                        pool_db_source_id=source.id,
                        pool_account_snapshot_id=snapshot.id,
                        window_hours=window_hours,
                        captured_at=captured_at,
                    )

                usage_rows = grouped_rows.get(snapshot.remote_account_id, [])
                first_token_values = [int(row["first_token_ms"]) for row in usage_rows if row.get("first_token_ms") is not None]
                ranking.avg_first_token_ms_10 = (
                    sum(first_token_values) / len(first_token_values)
                    if first_token_values
                    else None
                )
                ranking.max_first_token_ms_10 = max(first_token_values) if first_token_values else None
                ranking.slow_over_20s_count_10 = sum(1 for value in first_token_values if value > 20000)
                ranking.latest_first_token_ms = first_token_values[0] if first_token_values else None
                ranking.latest_used_at = (
                    self._ensure_aware(usage_rows[0]["created_at"])
                    if usage_rows
                    else None
                )
                ranking.recent_first_token_values_json = first_token_values
                ranking.captured_at = captured_at
                db.add(ranking)

    def _upsert_account_snapshots(
        self,
        db: Session,
        source: PoolDbSource,
        remote_rows: list[dict],
    ) -> list[int]:
        now = datetime.now(timezone.utc)
        existing_by_remote_id = {
            snapshot.remote_account_id: snapshot
            for snapshot in db.scalars(
                select(PoolAccountSnapshot).where(PoolAccountSnapshot.pool_db_source_id == source.id)
            )
        }
        active_remote_ids: set[int] = set()
        snapshot_ids: list[int] = []
        for row in remote_rows:
            remote_account_id = int(row["id"])
            active_remote_ids.add(remote_account_id)
            sanitized_row = self._sanitize_legacy_auto_circuit_row(source, remote_account_id, row)
            snapshot = existing_by_remote_id.get(remote_account_id)
            if snapshot is None:
                snapshot = PoolAccountSnapshot(
                    pool_db_source_id=source.id,
                    remote_account_id=remote_account_id,
                    raw_payload_json={},
                    synced_at=now,
                )
            snapshot.name = row["name"]
            snapshot.platform = sanitized_row["platform"]
            snapshot.type = sanitized_row["type"]
            snapshot.status = sanitized_row["status"]
            snapshot.schedulable = bool(sanitized_row["schedulable"])
            snapshot.rate_multiplier = Decimal(str(sanitized_row["rate_multiplier"] or 1))
            snapshot.priority = int(sanitized_row["priority"] or 0)
            snapshot.concurrency = int(sanitized_row["concurrency"] or 0)
            snapshot.load_factor = int(sanitized_row["load_factor"]) if sanitized_row["load_factor"] is not None else None
            snapshot.group_names_json = list(sanitized_row["group_names_json"] or [])
            snapshot.last_used_at = self._ensure_aware(sanitized_row["last_used_at"])
            snapshot.expires_at = self._ensure_aware(sanitized_row["expires_at"])
            snapshot.rate_limited_at = self._ensure_aware(sanitized_row["rate_limited_at"])
            snapshot.rate_limit_reset_at = self._ensure_aware(sanitized_row["rate_limit_reset_at"])
            snapshot.overload_until = self._ensure_aware(sanitized_row["overload_until"])
            snapshot.temp_unschedulable_until = self._ensure_aware(sanitized_row["temp_unschedulable_until"])
            snapshot.temp_unschedulable_reason = sanitized_row["temp_unschedulable_reason"]
            snapshot.error_message = sanitized_row["error_message"]
            existing_meta = self._get_dispatch_meta(snapshot)
            snapshot.raw_payload_json = self._make_json_safe({**sanitized_row})
            if existing_meta:
                self._set_dispatch_meta(snapshot, existing_meta)
            snapshot.synced_at = now
            db.add(snapshot)
            db.flush()
            snapshot_ids.append(snapshot.id)

            if not list(
                db.scalars(
                    select(PoolDispatchPolicy).where(
                        PoolDispatchPolicy.pool_account_snapshot_id == snapshot.id
                    )
                )
            ):
                db.add(
                    PoolDispatchPolicy(
                        pool_account_snapshot_id=snapshot.id,
                        auto_circuit_enabled=True,
                        recover_after_minutes=10,
                        slow_alert_threshold_ms=20000,
                        slow_alert_count_threshold=4,
                        circuit_threshold_ms=50000,
                    )
                )

        stale_snapshots = [
            snapshot
            for remote_id, snapshot in existing_by_remote_id.items()
            if remote_id not in active_remote_ids
        ]
        stale_ids = [snapshot.id for snapshot in stale_snapshots]
        if stale_ids:
            db.execute(
                delete(PoolRankingSnapshot).where(
                    PoolRankingSnapshot.pool_account_snapshot_id.in_(stale_ids)
                )
            )
            db.execute(
                delete(PoolAccountMetricSnapshot).where(
                    PoolAccountMetricSnapshot.pool_account_snapshot_id.in_(stale_ids)
                )
            )
            db.execute(
                delete(PoolDispatchPolicy).where(
                    PoolDispatchPolicy.pool_account_snapshot_id.in_(stale_ids)
                )
            )
            db.execute(
                delete(PoolAccountSnapshot).where(PoolAccountSnapshot.id.in_(stale_ids))
            )

        if not list(
            db.scalars(
                select(PoolDispatchPolicy).where(
                    PoolDispatchPolicy.pool_db_source_id == source.id,
                    PoolDispatchPolicy.pool_account_snapshot_id.is_(None),
                )
            )
        ):
            db.add(
                PoolDispatchPolicy(
                    pool_db_source_id=source.id,
                    auto_circuit_enabled=True,
                    recover_after_minutes=10,
                    slow_alert_threshold_ms=20000,
                    slow_alert_count_threshold=4,
                    circuit_threshold_ms=50000,
                )
            )

        db.commit()
        return snapshot_ids

    def _refresh_account_metrics(self, db: Session, source: PoolDbSource, snapshot_ids: Iterable[int]) -> None:
        snapshots = list(
            db.scalars(select(PoolAccountSnapshot).where(PoolAccountSnapshot.id.in_(list(snapshot_ids))))
        )
        if not snapshots:
            return

        source_policy = self._resolve_source_policy(db, source.id)
        remote_account_ids = [snapshot.remote_account_id for snapshot in snapshots]

        with pool_db_client_factory.connect(source) as connection:
            recent_usage_rows = self._query_recent_usage_rows(connection, remote_account_ids)
            usage_stats = self._query_usage_cost_stats(connection, remote_account_ids)
            for snapshot in snapshots:
                rows = recent_usage_rows.get(snapshot.remote_account_id, [])
                usage_stat = usage_stats.get(snapshot.remote_account_id, {})
                first_token_values = [int(row["first_token_ms"]) for row in rows]
                latest_used_at = self._ensure_aware(rows[0]["created_at"]) if rows else snapshot.last_used_at
                avg_value = (
                    sum(first_token_values) / len(first_token_values) if first_token_values else None
                )
                max_value = max(first_token_values) if first_token_values else None
                slow_count = sum(1 for value in first_token_values if value > 20000)
                latest_value = first_token_values[0] if first_token_values else None
                metric = db.scalar(
                    select(PoolAccountMetricSnapshot).where(
                        PoolAccountMetricSnapshot.pool_account_snapshot_id == snapshot.id
                    )
                )
                if metric is None:
                    metric = PoolAccountMetricSnapshot(
                        pool_account_snapshot_id=snapshot.id,
                        captured_at=datetime.now(timezone.utc),
                    )
                metric.avg_first_token_ms_10 = avg_value
                metric.max_first_token_ms_10 = max_value
                metric.slow_over_20s_count_10 = slow_count
                metric.latest_first_token_ms = latest_value
                metric.latest_used_at = latest_used_at
                metric.recent_first_token_values_json = first_token_values
                metric.recent_usage_json = self._build_recent_usage_payload(rows)
                metric.usage_count_1d = int(usage_stat.get("usage_count_1d") or 0)
                metric.actual_cost_1d = float(usage_stat.get("actual_cost_1d") or 0)
                metric.actual_cost_7d = float(usage_stat.get("actual_cost_7d") or 0)
                metric.capacity_status = self._determine_capacity_status(snapshot, avg_value, slow_count)
                metric.circuit_status = "degraded" if self._priority_penalty_level(snapshot) > 0 else "open"
                policy = self._resolve_policy(db, source.id, snapshot.id, source_policy)
                self._apply_dispatch_scores(snapshot, metric, policy)
                metric.captured_at = datetime.now(timezone.utc)
                db.add(metric)
            self._refresh_ranking_snapshots(db, source, snapshots, connection)
        db.commit()

    def _evaluate_slow_alerts(self, db: Session, source: PoolDbSource, snapshot_ids: Iterable[int]) -> None:
        rule = self._get_or_create_pool_slow_alert_rule(db)
        if rule is None:
            return
        metric_rows = list(
            db.execute(
                select(PoolAccountSnapshot, PoolAccountMetricSnapshot)
                .join(
                    PoolAccountMetricSnapshot,
                    PoolAccountMetricSnapshot.pool_account_snapshot_id == PoolAccountSnapshot.id,
                )
                .where(PoolAccountSnapshot.id.in_(list(snapshot_ids)))
            ).all()
        )
        now = datetime.now(timezone.utc)
        for snapshot, metric in metric_rows:
            if metric.slow_over_20s_count_10 < 4:
                continue
            dedupe_key = f"pool_first_token_slow:{snapshot.id}"
            existing = db.scalar(
                select(func.count(AlertEvent.id)).where(
                    AlertEvent.dedupe_key == dedupe_key,
                    AlertEvent.triggered_at >= now - timedelta(minutes=rule.cooldown_minutes),
                )
            )
            if existing:
                continue
            db.add(
                AlertEvent(
                    alert_rule_id=rule.id,
                    entity_type="pool_account",
                    entity_key=str(snapshot.id),
                    dedupe_key=dedupe_key,
                    severity=rule.severity,
                    title=f"号池账号首 Token 偏慢 - {snapshot.name}",
                    message=f"{snapshot.name} 最近 10 次中有 {metric.slow_over_20s_count_10} 次超过 20 秒",
                    payload_json={
                        "source_id": source.id,
                        "source_name": source.name,
                        "account_id": snapshot.remote_account_id,
                        "avg_first_token_ms_10": float(metric.avg_first_token_ms_10 or 0),
                        "slow_over_20s_count_10": metric.slow_over_20s_count_10,
                    },
                    status="new",
                    triggered_at=now,
                )
            )
        db.commit()

    def _run_auto_circuit(self, db: Session, source: PoolDbSource, snapshot_ids: Iterable[int]) -> None:
        rows = list(
            db.execute(
                select(PoolAccountSnapshot, PoolAccountMetricSnapshot)
                .join(
                    PoolAccountMetricSnapshot,
                    PoolAccountMetricSnapshot.pool_account_snapshot_id == PoolAccountSnapshot.id,
                )
                .where(PoolAccountSnapshot.id.in_(list(snapshot_ids)))
            ).all()
        )
        source_policy = self._resolve_source_policy(db, source.id)
        for snapshot, metric in rows:
            policy = self._resolve_policy(db, source.id, snapshot.id, source_policy)
            if not policy.auto_circuit_enabled:
                continue
            if metric.latest_first_token_ms is None or metric.latest_first_token_ms < policy.circuit_threshold_ms:
                continue
            current_until = self._priority_recover_at_datetime(snapshot)
            if self._priority_penalty_level(snapshot) > 0 and current_until and current_until > datetime.now(timezone.utc):
                continue

            before_payload = self._snapshot_dispatch_state(snapshot)
            self._apply_priority_penalty(
                db,
                source,
                snapshot,
                policy=policy,
                latest_first_token_ms=metric.latest_first_token_ms,
                now=datetime.now(timezone.utc),
            )
            db.add(snapshot)
            if metric is not None:
                metric.circuit_status = "degraded"
                metric.capacity_status = "circuit_open"
                metric.captured_at = datetime.now(timezone.utc)
                db.add(metric)
            self._record_dispatch_event(
                db,
                source=source,
                snapshot=snapshot,
                event_type="auto_circuit",
                actor="system",
                reason="首 Token 超过熔断阈值，自动下调优先级",
                before_value_json=before_payload,
                after_value_json=self._snapshot_dispatch_state(snapshot),
                payload_json={
                    "latest_first_token_ms": metric.latest_first_token_ms,
                    "priority": snapshot.priority,
                    "priority_penalty_level": self._priority_penalty_level(snapshot),
                    "priority_penalty_value": self._priority_penalty_value(snapshot),
                    "priority_recover_at": self._priority_recover_at(snapshot),
                },
            )
            db.commit()

    def _resolve_source_policy(self, db: Session, source_id: int) -> PoolDispatchPolicy:
        policy = db.scalar(
            select(PoolDispatchPolicy).where(
                PoolDispatchPolicy.pool_db_source_id == source_id,
                PoolDispatchPolicy.pool_account_snapshot_id.is_(None),
            )
        )
        if policy is None:
            policy = PoolDispatchPolicy(pool_db_source_id=source_id)
            db.add(policy)
            db.commit()
            db.refresh(policy)
        return policy

    def _resolve_policy(
        self,
        db: Session,
        source_id: int,
        snapshot_id: int,
        source_policy: PoolDispatchPolicy,
    ) -> PoolDispatchPolicy:
        policy = db.scalar(
            select(PoolDispatchPolicy).where(
                PoolDispatchPolicy.pool_account_snapshot_id == snapshot_id
            )
        )
        if policy is None or not policy.is_weight_override_enabled:
            return source_policy
        return policy

    def _apply_dispatch_scores(
        self,
        snapshot: PoolAccountSnapshot,
        metric: PoolAccountMetricSnapshot,
        policy: PoolDispatchPolicy,
    ) -> None:
        speed_score = self._calculate_speed_score(metric.avg_first_token_ms_10, metric.latest_first_token_ms, metric.max_first_token_ms_10)
        stability_score = self._calculate_stability_score(
            metric.slow_over_20s_count_10,
            snapshot.error_message,
            snapshot.status,
            metric.capacity_status,
        )
        capacity_score = self._calculate_capacity_score(snapshot.concurrency, snapshot.load_factor, snapshot.last_used_at)
        cost_score = self._calculate_cost_score(snapshot.rate_multiplier)
        priority_score = self._calculate_priority_score(snapshot.priority)
        maturity_score = self._calculate_maturity_score(metric.usage_count_1d)

        metric.speed_score = speed_score
        metric.stability_score = stability_score
        metric.capacity_score = capacity_score
        metric.cost_score = cost_score
        metric.priority_score = priority_score
        metric.maturity_score = maturity_score

        eligible, block_reason = self._determine_dispatch_eligibility(snapshot, metric)
        metric.is_dispatch_eligible = eligible
        metric.dispatch_block_reason = block_reason

        dispatch_score = (
            speed_score * float(policy.speed_weight)
            + stability_score * float(policy.stability_weight)
            + capacity_score * float(policy.capacity_weight)
            + cost_score * float(policy.cost_weight)
            + priority_score * float(policy.priority_weight)
            + maturity_score * float(policy.maturity_weight)
        )
        total_weight = (
            float(policy.speed_weight)
            + float(policy.stability_weight)
            + float(policy.capacity_weight)
            + float(policy.cost_weight)
            + float(policy.priority_weight)
            + float(policy.maturity_weight)
        ) or 1
        dispatch_score = dispatch_score / total_weight * 100
        metric.dispatch_score = dispatch_score

        status_factor = self._status_weight_factor(metric.capacity_status)
        manual_bias = max(float(policy.manual_weight_bias or 1), 0)
        metric.dispatch_weight = 0 if not eligible else dispatch_score * status_factor * manual_bias

    def refresh_account_scoring(
        self,
        db: Session,
        snapshot: PoolAccountSnapshot,
        source: PoolDbSource,
    ) -> PoolAccountMetricSnapshot | None:
        metric = db.scalar(
            select(PoolAccountMetricSnapshot).where(
                PoolAccountMetricSnapshot.pool_account_snapshot_id == snapshot.id
            )
        )
        if metric is None:
            return None

        source_policy = self._resolve_source_policy(db, source.id)
        policy = self._resolve_policy(db, source.id, snapshot.id, source_policy)
        metric.capacity_status = self._determine_capacity_status(
            snapshot,
            metric.avg_first_token_ms_10,
            metric.slow_over_20s_count_10,
        )
        metric.circuit_status = "degraded" if self._priority_penalty_level(snapshot) > 0 else "open"
        self._apply_dispatch_scores(snapshot, metric, policy)
        metric.captured_at = datetime.now(timezone.utc)
        db.add(metric)
        return metric

    def _determine_dispatch_eligibility(
        self,
        snapshot: PoolAccountSnapshot,
        metric: PoolAccountMetricSnapshot,
    ) -> tuple[bool, str | None]:
        now = datetime.now(timezone.utc)
        expires_at = self._ensure_aware(snapshot.expires_at)
        temp_until = self._priority_recover_at_datetime(snapshot)
        rate_limit_reset = self._ensure_aware(snapshot.rate_limit_reset_at)
        overload_until = self._ensure_aware(snapshot.overload_until)

        if not snapshot.schedulable:
            return False, "manual_disabled"
        if expires_at and expires_at <= now:
            return False, "expired"
        if self._priority_penalty_level(snapshot) > 0 and temp_until and temp_until > now:
            return True, "priority_degraded"
        if rate_limit_reset and rate_limit_reset > now:
            return False, "rate_limited"
        if overload_until and overload_until > now:
            return False, "overloaded"
        if snapshot.status in {"error", "invalid", "disabled"}:
            return False, "remote_status_blocked"
        if metric.capacity_status == "manual_disabled":
            return False, "manual_disabled"
        return True, None

    def _calculate_speed_score(
        self,
        avg_first_token_ms_10: float | None,
        latest_first_token_ms: int | None,
        max_first_token_ms_10: int | None,
    ) -> float:
        avg_component = self._score_latency(avg_first_token_ms_10)
        latest_component = self._score_latency(latest_first_token_ms)
        max_component = self._score_latency(max_first_token_ms_10)
        return (avg_component * 0.6) + (latest_component * 0.27) + (max_component * 0.13)

    def _calculate_stability_score(
        self,
        slow_over_20s_count_10: int,
        error_message: str | None,
        remote_status: str | None,
        capacity_status: str,
    ) -> float:
        if slow_over_20s_count_10 >= 4:
            base = 0
        elif slow_over_20s_count_10 == 3:
            base = 20
        elif slow_over_20s_count_10 == 2:
            base = 45
        elif slow_over_20s_count_10 == 1:
            base = 72
        else:
            base = 100
        if error_message:
            base *= 0.8
        if remote_status in {"error", "invalid", "disabled"}:
            base *= 0.5
        if capacity_status == "warning":
            base *= 0.6
        elif capacity_status == "tight":
            base *= 0.85
        return max(min(base, 100), 0)

    def _calculate_capacity_score(
        self,
        concurrency: int | None,
        load_factor: int | None,
        last_used_at: datetime | None,
    ) -> float:
        concurrency_part = min(max((concurrency or 0) / 10, 0), 1) * 45
        normalized_load = 1 if load_factor is None else max(0, min(1, 1 - (load_factor / 100)))
        load_part = normalized_load * 40
        recency_part = 15
        if last_used_at is not None:
            delta_minutes = max((datetime.now(timezone.utc) - self._ensure_aware(last_used_at)).total_seconds() / 60, 0)
            if delta_minutes > 720:
                recency_part = 6
            elif delta_minutes > 180:
                recency_part = 10
        return max(min(concurrency_part + load_part + recency_part, 100), 0)

    def _calculate_cost_score(self, rate_multiplier: Decimal | float | int | None) -> float:
        value = float(rate_multiplier or 1)
        if value <= 1:
            return 100
        if value <= 1.2:
            return 80
        if value <= 1.5:
            return 60
        if value <= 2:
            return 30
        return 0

    def _calculate_priority_score(self, priority: int | None) -> float:
        value = max(int(priority or 0), 0)
        return max(min(100 - min(value, 100), 100), 0)

    def _calculate_maturity_score(self, usage_count_1d: int | None) -> float:
        value = int(usage_count_1d or 0)
        if value >= 50:
            return 100
        if value >= 20:
            return 80
        if value >= 10:
            return 60
        if value >= 3:
            return 40
        if value >= 1:
            return 20
        return 0

    def _score_latency(self, value: float | int | None) -> float:
        if value is None:
            return 0
        numeric = float(value)
        if not isfinite(numeric):
            return 0
        if numeric <= 3000:
            return 100
        if numeric <= 5000:
            return 88
        if numeric <= 8000:
            return 70
        if numeric <= 12000:
            return 52
        if numeric <= 20000:
            return 24
        return 0

    def _status_weight_factor(self, capacity_status: str) -> float:
        if capacity_status == "healthy":
            return 1
        if capacity_status == "tight":
            return 0.85
        if capacity_status == "warning":
            return 0.6
        if capacity_status == "circuit_open":
            return 0.35
        return 0

    def _write_remote_schedulable_state(
        self,
        source: PoolDbSource,
        remote_account_id: int,
        *,
        schedulable: bool,
    ) -> None:
        with pool_db_client_factory.connect(source) as connection:
            connection.execute(
                text(
                    """
                    update accounts
                    set schedulable = :schedulable,
                        temp_unschedulable_until = null,
                        temp_unschedulable_reason = null
                    where id = :account_id
                    """
                ),
                {
                    "schedulable": schedulable,
                    "account_id": remote_account_id,
                },
            )
            connection.commit()

    def _write_remote_dispatch_state(
        self,
        source: PoolDbSource,
        remote_account_id: int,
        *,
        priority: int,
    ) -> None:
        with pool_db_client_factory.connect(source) as connection:
            connection.execute(
                text(
                    """
                    update accounts
                    set priority = :priority
                    where id = :account_id
                    """
                ),
                {
                    "priority": int(priority),
                    "account_id": remote_account_id,
                },
            )
            connection.commit()

    def _write_remote_auto_circuit_marker(
        self,
        source: PoolDbSource,
        remote_account_id: int,
        *,
        temp_unschedulable_until: datetime | None,
        temp_unschedulable_reason: str | None,
    ) -> None:
        with pool_db_client_factory.connect(source) as connection:
            connection.execute(
                text(
                    """
                    update accounts
                    set temp_unschedulable_until = :temp_unschedulable_until,
                        temp_unschedulable_reason = :temp_unschedulable_reason
                    where id = :account_id
                    """
                ),
                {
                    "temp_unschedulable_until": temp_unschedulable_until,
                    "temp_unschedulable_reason": temp_unschedulable_reason,
                    "account_id": remote_account_id,
                },
            )
            connection.commit()

    def _write_remote_rate_multiplier(
        self,
        source: PoolDbSource,
        remote_account_id: int,
        *,
        rate_multiplier: float,
    ) -> None:
        with pool_db_client_factory.connect(source) as connection:
            connection.execute(
                text(
                    """
                    update accounts
                    set rate_multiplier = :rate_multiplier
                    where id = :account_id
                    """
                ),
                {
                    "rate_multiplier": rate_multiplier,
                    "account_id": remote_account_id,
                },
            )
            connection.commit()

    def _has_recent_circuit_hit(self, source: PoolDbSource, remote_account_id: int, *, since: datetime) -> bool:
        with pool_db_client_factory.connect(source) as connection:
            row = connection.execute(
                text(
                    """
                    select count(*)
                    from usage_logs
                    where account_id = :account_id
                      and first_token_ms >= 50000
                      and created_at >= :since_at
                    """
                ),
                {"account_id": remote_account_id, "since_at": since},
            ).one()
            return int(row[0] or 0) > 0

    def _record_dispatch_event(
        self,
        db: Session,
        *,
        source: PoolDbSource,
        snapshot: PoolAccountSnapshot | None,
        event_type: str,
        actor: str | None,
        reason: str | None,
        before_value_json: dict | None,
        after_value_json: dict | None,
        payload_json: dict | None = None,
        status: str = "success",
    ) -> None:
        db.add(
            PoolDispatchEvent(
                pool_db_source_id=source.id,
                pool_account_snapshot_id=snapshot.id if snapshot else None,
                event_type=event_type,
                status=status,
                actor=actor,
                reason=reason,
                before_value_json=self._make_json_safe(before_value_json),
                after_value_json=self._make_json_safe(after_value_json),
                payload_json=self._make_json_safe(payload_json),
                happened_at=datetime.now(timezone.utc),
            )
        )

    def _get_or_create_pool_slow_alert_rule(self, db: Session) -> AlertRule:
        rule = db.scalar(select(AlertRule).where(AlertRule.trigger_type == "pool_first_token_slow"))
        if rule is None:
            rule = AlertRule(
                name="号池首 Token 慢请求提醒",
                target_scope_json={"entity_type": "pool_account"},
                trigger_type="pool_first_token_slow",
                severity="warning",
                config_json={
                    "slow_alert_threshold_ms": 20000,
                    "slow_alert_count_threshold": 4,
                },
                cooldown_minutes=30,
                channel_json={},
                is_enabled=True,
            )
            db.add(rule)
            db.commit()
            db.refresh(rule)
        return rule

    def _determine_capacity_status(
        self,
        snapshot: PoolAccountSnapshot,
        avg_first_token_ms_10: float | None,
        slow_over_20s_count_10: int,
    ) -> str:
        now = datetime.now(timezone.utc)
        expires_at = self._ensure_aware(snapshot.expires_at)
        temp_until = self._priority_recover_at_datetime(snapshot)
        rate_limit_reset = self._ensure_aware(snapshot.rate_limit_reset_at)
        overload_until = self._ensure_aware(snapshot.overload_until)

        if expires_at and expires_at <= now:
            return "expired"
        if self._priority_penalty_level(snapshot) > 0 and temp_until and temp_until > now:
            return "circuit_open"
        if rate_limit_reset and rate_limit_reset > now:
            return "rate_limited"
        if overload_until and overload_until > now:
            return "overloaded"
        if not snapshot.schedulable:
            return "manual_disabled"
        if slow_over_20s_count_10 >= 4:
            return "warning"
        if (avg_first_token_ms_10 or 0) > 10000 or slow_over_20s_count_10 > 0:
            return "tight"
        return "healthy"

    def _get_dispatch_meta(self, snapshot: PoolAccountSnapshot) -> dict:
        raw = snapshot.raw_payload_json or {}
        meta = raw.get(DISPATCH_META_KEY, {})
        return meta if isinstance(meta, dict) else {}

    def _is_legacy_auto_circuit_state(
        self,
        *,
        temp_unschedulable_reason: str | None,
        raw_payload_json: dict | None = None,
    ) -> bool:
        if temp_unschedulable_reason == AUTO_CIRCUIT_REASON:
            return True
        if isinstance(raw_payload_json, dict):
            return raw_payload_json.get("temp_unschedulable_reason") == AUTO_CIRCUIT_REASON
        return False

    def _sanitize_legacy_auto_circuit_row(
        self,
        source: PoolDbSource,
        remote_account_id: int,
        row: dict,
    ) -> dict:
        sanitized = dict(row)
        if not self._is_legacy_auto_circuit_state(
            temp_unschedulable_reason=sanitized.get("temp_unschedulable_reason"),
            raw_payload_json=sanitized,
        ):
            return sanitized
        self._recover_legacy_auto_circuit_remote_state(source, remote_account_id)
        sanitized["schedulable"] = True
        sanitized["temp_unschedulable_until"] = None
        sanitized["temp_unschedulable_reason"] = None
        return sanitized

    def _repair_legacy_auto_circuit_snapshots(
        self,
        db: Session,
        source: PoolDbSource,
        *,
        snapshot_ids: Iterable[int],
    ) -> list[int]:
        repaired_ids: list[int] = []
        snapshots = list(
            db.scalars(
                select(PoolAccountSnapshot).where(
                    PoolAccountSnapshot.id.in_(list(snapshot_ids)),
                )
            )
        )
        for snapshot in snapshots:
            if not self._is_legacy_auto_circuit_state(
                temp_unschedulable_reason=snapshot.temp_unschedulable_reason,
                raw_payload_json=snapshot.raw_payload_json,
            ):
                continue
            self._recover_legacy_auto_circuit_remote_state(source, snapshot.remote_account_id)
            snapshot.schedulable = True
            snapshot.temp_unschedulable_until = None
            snapshot.temp_unschedulable_reason = None
            snapshot.raw_payload_json = self._make_json_safe(
                self._clear_legacy_auto_circuit_payload(snapshot.raw_payload_json)
            )
            snapshot.synced_at = datetime.now(timezone.utc)
            db.add(snapshot)
            repaired_ids.append(snapshot.id)
        if repaired_ids:
            db.flush()
        return repaired_ids

    def _clear_legacy_auto_circuit_payload(self, payload: dict | None) -> dict:
        sanitized = dict(payload or {})
        if not self._is_legacy_auto_circuit_state(
            temp_unschedulable_reason=sanitized.get("temp_unschedulable_reason"),
            raw_payload_json=sanitized,
        ):
            return sanitized
        sanitized["schedulable"] = True
        sanitized["temp_unschedulable_until"] = None
        sanitized["temp_unschedulable_reason"] = None
        return sanitized

    def _set_dispatch_meta(self, snapshot: PoolAccountSnapshot, meta: dict) -> None:
        raw = dict(snapshot.raw_payload_json or {})
        raw[DISPATCH_META_KEY] = self._make_json_safe(meta)
        snapshot.raw_payload_json = raw

    def _resolve_base_priority(self, snapshot: PoolAccountSnapshot) -> int:
        meta = self._get_dispatch_meta(snapshot)
        base_priority = meta.get("base_priority")
        if base_priority is not None:
            return int(base_priority)
        return max(int(snapshot.priority or 0), 0)

    def _priority_penalty_steps(self) -> list[int]:
        return [2, 5, 9, 15, 24, 36, 54, 80, 120]

    def _priority_penalty_level(self, snapshot: PoolAccountSnapshot) -> int:
        return int(self._get_dispatch_meta(snapshot).get("priority_penalty_level") or 0)

    def _priority_penalty_value(self, snapshot: PoolAccountSnapshot) -> int:
        return int(self._get_dispatch_meta(snapshot).get("priority_penalty_value") or 0)

    def _priority_recover_at(self, snapshot: PoolAccountSnapshot) -> str | None:
        value = self._get_dispatch_meta(snapshot).get("priority_recover_at")
        if value is None:
            return None
        if isinstance(value, str):
            return value
        if isinstance(value, datetime):
            return self._ensure_aware(value).isoformat()
        return str(value)

    def _priority_recover_at_datetime(self, snapshot: PoolAccountSnapshot) -> datetime | None:
        value = self._get_dispatch_meta(snapshot).get("priority_recover_at")
        if value is None:
            return None
        if isinstance(value, datetime):
            return self._ensure_aware(value)
        if isinstance(value, str):
            return self._ensure_aware(parse_datetime(value))
        return None

    def _apply_priority_penalty(
        self,
        db: Session,
        source: PoolDbSource,
        snapshot: PoolAccountSnapshot,
        *,
        policy: PoolDispatchPolicy,
        latest_first_token_ms: int | None,
        now: datetime,
    ) -> None:
        meta = self._get_dispatch_meta(snapshot)
        base_priority = int(meta.get("base_priority") or snapshot.priority or 0)
        current_level = int(meta.get("priority_penalty_level") or 0)
        next_level = min(current_level + 1, len(self._priority_penalty_steps()))
        penalty_value = self._priority_penalty_steps()[next_level - 1]
        target_priority = min(base_priority + penalty_value, MAX_REMOTE_PRIORITY)
        recover_at = now + timedelta(minutes=int(policy.recover_after_minutes or 10))
        self._write_remote_dispatch_state(
            source,
            snapshot.remote_account_id,
            priority=target_priority,
        )
        snapshot.priority = target_priority
        self._clear_auto_circuit_marker(source, snapshot)
        self._set_dispatch_meta(
            snapshot,
            {
                **meta,
                "base_priority": base_priority,
                "priority_penalty_level": next_level,
                "priority_penalty_value": penalty_value,
                "priority_recover_at": recover_at,
                "last_auto_degraded_at": now,
                "last_auto_latest_first_token_ms": latest_first_token_ms,
            },
        )
        snapshot.synced_at = now
        self.refresh_account_scoring(db, snapshot, source)

    def _apply_priority_recover_step(
        self,
        db: Session,
        source: PoolDbSource,
        snapshot: PoolAccountSnapshot,
        *,
        now: datetime,
        recover_after_minutes: int,
    ) -> None:
        meta = self._get_dispatch_meta(snapshot)
        base_priority = int(meta.get("base_priority") or snapshot.priority or 0)
        current_level = int(meta.get("priority_penalty_level") or 0)
        next_level = max(current_level - 1, 0)
        penalty_value = self._priority_penalty_steps()[next_level - 1] if next_level > 0 else 0
        target_priority = min(base_priority + penalty_value, MAX_REMOTE_PRIORITY)
        recover_at = now + timedelta(minutes=int(recover_after_minutes or 10)) if next_level > 0 else None
        self._write_remote_dispatch_state(
            source,
            snapshot.remote_account_id,
            priority=target_priority,
        )
        snapshot.priority = target_priority
        self._clear_auto_circuit_marker(source, snapshot)
        self._set_dispatch_meta(
            snapshot,
            {
                **meta,
                "base_priority": base_priority,
                "priority_penalty_level": next_level,
                "priority_penalty_value": penalty_value,
                "priority_recover_at": recover_at,
                "last_auto_recovered_at": now,
            },
        )
        snapshot.synced_at = now
        self.refresh_account_scoring(db, snapshot, source)

    def _snapshot_dispatch_state(self, snapshot: PoolAccountSnapshot) -> dict:
        meta = self._get_dispatch_meta(snapshot)
        return {
            "schedulable": snapshot.schedulable,
            "priority": snapshot.priority,
            "base_priority": int(meta.get("base_priority") or snapshot.priority or 0),
            "priority_penalty_level": int(meta.get("priority_penalty_level") or 0),
            "priority_penalty_value": int(meta.get("priority_penalty_value") or 0),
            "priority_recover_at": meta.get("priority_recover_at"),
        }

    def _clear_auto_circuit_marker(self, source: PoolDbSource, snapshot: PoolAccountSnapshot) -> None:
        if snapshot.temp_unschedulable_reason != AUTO_CIRCUIT_REASON and snapshot.temp_unschedulable_until is None:
            return
        self._write_remote_auto_circuit_marker(
            source,
            snapshot.remote_account_id,
            temp_unschedulable_until=None,
            temp_unschedulable_reason=None,
        )
        snapshot.temp_unschedulable_until = None
        snapshot.temp_unschedulable_reason = None

    def _recover_legacy_auto_circuit_remote_state(
        self,
        source: PoolDbSource,
        remote_account_id: int,
    ) -> None:
        self._write_remote_schedulable_state(
            source,
            remote_account_id,
            schedulable=True,
        )

    def _ensure_aware(self, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    def _make_json_safe(self, value):
        if value is None:
            return None
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, datetime):
            return self._ensure_aware(value).isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, RowMapping):
            return {str(key): self._make_json_safe(item) for key, item in value.items()}
        if isinstance(value, dict):
            return {str(key): self._make_json_safe(item) for key, item in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [self._make_json_safe(item) for item in value]
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return value


pool_dispatch_service = PoolDispatchService()
