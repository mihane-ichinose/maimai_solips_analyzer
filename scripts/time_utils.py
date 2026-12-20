from datetime import datetime
from zoneinfo import ZoneInfo

EASTERN_TIMEZONE = ZoneInfo("America/New_York")


def now_eastern() -> datetime:
    return datetime.now(EASTERN_TIMEZONE)


def format_eastern_timestamp(value: str | datetime) -> str:
    if isinstance(value, datetime):
        timestamp = value
        original_value = value.isoformat()
    else:
        original_value = value
        try:
            timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value

    if timestamp.tzinfo is None:
        return original_value

    timestamp = timestamp.astimezone(EASTERN_TIMEZONE)
    utc_offset = timestamp.utcoffset()
    if utc_offset is None:
        return original_value

    offset_minutes = int(utc_offset.total_seconds() // 60)
    offset_sign = "+" if offset_minutes >= 0 else "-"
    offset_hours, offset_minutes = divmod(abs(offset_minutes), 60)
    return (
        f"{timestamp:%Y-%m-%d %H:%M:%S} "
        f"(UTC{offset_sign}{offset_hours}:{offset_minutes:02d})"
    )
