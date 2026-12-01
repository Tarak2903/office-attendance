"""Time helpers. All timestamps are timezone-aware; naive datetimes are rejected."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

Clock = Callable[[], datetime]

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def now_utc() -> datetime:
    """Current time in UTC. Injected as the default clock; tests pass their own."""
    return datetime.now(UTC)


def _require_aware(value: datetime) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("naive datetime not allowed")


def work_date(now: datetime, tz: str) -> str:
    """Calendar day (YYYY-MM-DD) that `now` falls on in the office time zone."""
    _require_aware(now)
    return now.astimezone(ZoneInfo(tz)).date().isoformat()


def iso_utc(value: datetime) -> str:
    """ISO-8601 UTC string with a trailing Z, second precision."""
    _require_aware(value)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    _require_aware(parsed)
    return parsed


def local_hhmm(value: str, tz: str) -> str:
    """Format a stored UTC timestamp as HH:MM in the office time zone."""
    return parse_iso(value).astimezone(ZoneInfo(tz)).strftime("%H:%M")


def parse_date(value: str) -> date:
    """Strict YYYY-MM-DD parse. Raises ValueError on anything else."""
    if not isinstance(value, str) or not _DATE_RE.match(value):
        raise ValueError("expected YYYY-MM-DD")
    return date.fromisoformat(value)
