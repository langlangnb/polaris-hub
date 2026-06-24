from datetime import datetime, timezone


def ensure_utc_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_datetime(value: str | datetime | None) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return ensure_utc_datetime(value)
    value = value.replace("Z", "+00:00")
    try:
        return ensure_utc_datetime(datetime.fromisoformat(value))
    except ValueError:
        return None
