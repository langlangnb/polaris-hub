from datetime import datetime

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.models.data_source import DataSource
from app.models.group_rate import GroupRateSnapshot


class GroupRateNormalizer:
    def save_snapshots(
        self,
        db: Session,
        data_source: DataSource,
        items: list[dict],
        platform: str,
        captured_at: datetime,
    ) -> dict:
        stats = {
            "count": len(items),
            "inserted": 0,
            "updated": 0,
            "changed": 0,
            "unchanged": 0,
            "removed": 0,
        }
        seen_keys: set[str] = set()

        for item in items:
            group_external_id = str(item.get("id")) if item.get("id") is not None else None
            group_name = item.get("name", "")
            group_key = group_external_id or group_name
            if not group_key:
                continue
            seen_keys.add(str(group_key))
            group_desc = item.get("description")
            platform_name = item.get("platform") if platform == "sub2api" else platform
            rate_multiplier = float(item.get("rate_multiplier", 0))
            status = item.get("status")

            key_column = (
                GroupRateSnapshot.group_external_id
                if group_external_id
                else GroupRateSnapshot.group_name
            )
            latest = db.scalars(
                select(GroupRateSnapshot)
                .where(
                    GroupRateSnapshot.data_source_id == data_source.id,
                    key_column == (group_external_id or group_name),
                )
                .order_by(desc(GroupRateSnapshot.captured_at), desc(GroupRateSnapshot.id))
                .limit(1)
            ).first()

            direction, previous_rate, rate_change = self._build_change_meta(latest, rate_multiplier, status)
            rate_change_percent = self._calculate_rate_change_percent(previous_rate, rate_change)
            raw_payload_json = self._with_sync_meta(
                item,
                direction=direction,
                previous_rate_multiplier=previous_rate,
                rate_change=rate_change,
                rate_change_percent=rate_change_percent,
                synced_at=captured_at,
            )

            if latest is not None and self._same_snapshot(
                latest,
                group_name=group_name,
                group_desc=group_desc,
                platform_name=platform_name,
                rate_multiplier=rate_multiplier,
                status=status,
            ):
                latest.group_name = group_name
                latest.captured_at = captured_at
                latest.raw_payload_json = raw_payload_json
                db.add(latest)
                stats["updated"] += 1
                stats["unchanged"] += 1
                continue

            db.add(
                GroupRateSnapshot(
                    data_source_id=data_source.id,
                    group_external_id=group_external_id,
                    group_name=group_name,
                    group_desc=group_desc,
                    platform_name=platform_name,
                    rate_multiplier=rate_multiplier,
                    status=status,
                    captured_at=captured_at,
                    raw_payload_json=raw_payload_json,
                )
            )
            stats["inserted"] += 1
            if direction in {"up", "down", "relisted"}:
                stats["changed"] += 1

        # Empty upstream responses are more likely transient provider issues than a full delisting.
        removed_count = self._mark_removed_groups(db, data_source, seen_keys, captured_at) if seen_keys else 0
        stats["removed"] = removed_count
        if removed_count:
            stats["changed"] += removed_count
        return stats

    def _latest_snapshots_for_source(self, db: Session, data_source: DataSource) -> list[GroupRateSnapshot]:
        row_number = func.row_number().over(
            partition_by=func.coalesce(GroupRateSnapshot.group_external_id, GroupRateSnapshot.group_name),
            order_by=(desc(GroupRateSnapshot.captured_at), desc(GroupRateSnapshot.id)),
        )
        latest_ids = (
            select(GroupRateSnapshot.id.label("id"), row_number.label("rn"))
            .where(GroupRateSnapshot.data_source_id == data_source.id)
            .subquery()
        )
        stmt = (
            select(GroupRateSnapshot)
            .join(latest_ids, GroupRateSnapshot.id == latest_ids.c.id)
            .where(latest_ids.c.rn == 1)
        )
        return list(db.scalars(stmt))

    def _mark_removed_groups(
        self,
        db: Session,
        data_source: DataSource,
        seen_keys: set[str],
        captured_at: datetime,
    ) -> int:
        removed_count = 0
        for latest in self._latest_snapshots_for_source(db, data_source):
            group_key = str(latest.group_external_id or latest.group_name)
            if group_key in seen_keys or latest.status == "removed":
                continue

            raw_payload_json = self._with_sync_meta(
                latest.raw_payload_json or {},
                direction="removed",
                previous_rate_multiplier=float(latest.rate_multiplier),
                rate_change=0,
                rate_change_percent=0,
                synced_at=captured_at,
            )
            db.add(
                GroupRateSnapshot(
                    data_source_id=data_source.id,
                    group_external_id=latest.group_external_id,
                    group_name=latest.group_name,
                    group_desc=latest.group_desc,
                    platform_name=latest.platform_name,
                    rate_multiplier=float(latest.rate_multiplier),
                    status="removed",
                    captured_at=captured_at,
                    raw_payload_json=raw_payload_json,
                )
            )
            removed_count += 1
        return removed_count

    def _build_change_meta(
        self,
        latest: GroupRateSnapshot | None,
        rate_multiplier: float,
        status: str | None,
    ) -> tuple[str, float | None, float | None]:
        if latest is None:
            return "first", None, None

        previous_rate = float(latest.rate_multiplier)
        rate_change = rate_multiplier - previous_rate
        if latest.status == "removed":
            return "relisted", previous_rate, rate_change
        if round(rate_change, 6) > 0:
            return "up", previous_rate, rate_change
        if round(rate_change, 6) < 0:
            return "down", previous_rate, rate_change
        if (latest.status or None) != (status or None):
            return "status_changed", previous_rate, 0
        return "same", previous_rate, 0

    def _with_sync_meta(
        self,
        payload: dict,
        *,
        direction: str,
        previous_rate_multiplier: float | None,
        rate_change: float | None,
        rate_change_percent: float | None,
        synced_at: datetime,
    ) -> dict:
        result = dict(payload)
        result["_sync"] = {
            "rate_change_direction": direction,
            "previous_rate_multiplier": previous_rate_multiplier,
            "rate_change": rate_change,
            "rate_change_percent": rate_change_percent,
            "synced_at": synced_at.isoformat(),
        }
        return result

    def _calculate_rate_change_percent(
        self,
        previous_rate_multiplier: float | None,
        rate_change: float | None,
    ) -> float | None:
        if previous_rate_multiplier is None or rate_change is None:
            return None
        if round(previous_rate_multiplier, 12) == 0:
            return None
        return (rate_change / previous_rate_multiplier) * 100

    def _same_snapshot(
        self,
        snapshot: GroupRateSnapshot,
        *,
        group_name: str,
        group_desc: str | None,
        platform_name: str | None,
        rate_multiplier: float,
        status: str | None,
    ) -> bool:
        return (
            snapshot.group_name == group_name
            and (snapshot.group_desc or None) == (group_desc or None)
            and (snapshot.platform_name or None) == (platform_name or None)
            and round(float(snapshot.rate_multiplier), 6) == round(float(rate_multiplier), 6)
            and (snapshot.status or None) == (status or None)
        )


group_rate_normalizer = GroupRateNormalizer()
