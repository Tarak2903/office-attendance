"""Attendance business rules. Identity always arrives as a verified `User`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from .repository import AlreadyExistsError, AttendanceRepository, ConditionFailedError
from .responses import ApiError
from .timeutil import Clock, iso_utc, local_hhmm, now_utc, parse_date, parse_iso, work_date

MAX_RANGE_DAYS = 62
ADMIN_GROUP = "admins"


@dataclass(frozen=True)
class User:
    sub: str
    username: str
    groups: tuple[str, ...] = ()

    @property
    def is_admin(self) -> bool:
        return ADMIN_GROUP in self.groups


def _status(item: dict[str, Any]) -> str:
    return "SIGNED_OUT" if item.get("signOutAt") else "SIGNED_IN"


def to_public(item: dict[str, Any]) -> dict[str, Any]:
    out = {
        "userId": item["userId"],
        "workDate": item["workDate"],
        "username": item.get("username"),
        "signInAt": item.get("signInAt"),
        "signOutAt": item.get("signOutAt"),
        "workedMinutes": int(item["workedMinutes"]) if "workedMinutes" in item else None,
        "tz": item.get("tz"),
        "status": _status(item),
    }
    return out


def _parse_date_param(value: str | None, name: str) -> str | None:
    if value is None or value == "":
        return None
    try:
        return parse_date(value).isoformat()
    except ValueError:
        msg = f"'{name}' must be a date in YYYY-MM-DD format"
        raise ApiError(400, "INVALID_DATE", msg) from None


class AttendanceService:
    def __init__(self, repo: AttendanceRepository, tz: str, clock: Clock = now_utc) -> None:
        self._repo = repo
        self._tz = tz
        self._clock = clock

    def _today(self) -> str:
        return work_date(self._clock(), self._tz)

    def today(self, user: User) -> dict[str, Any]:
        day = self._today()
        item = self._repo.get(user.sub, day)
        if item is None:
            return {"status": "NOT_SIGNED_IN", "workDate": day, "tz": self._tz}
        return to_public(item)

    def sign_in(self, user: User) -> dict[str, Any]:
        now = self._clock()
        stamp = iso_utc(now)
        item = {
            "userId": user.sub,
            "workDate": work_date(now, self._tz),
            "username": user.username,
            "signInAt": stamp,
            "tz": self._tz,
            "createdAt": stamp,
        }
        try:
            self._repo.put_sign_in(item)
        except AlreadyExistsError:
            existing = self._repo.get(user.sub, item["workDate"]) or {}
            at = existing.get("signInAt")
            when = f" at {local_hhmm(at, self._tz)}" if at else ""
            raise ApiError(409, "ALREADY_SIGNED_IN", f"You already signed in{when}.") from None
        return to_public(item)

    def sign_out(self, user: User) -> dict[str, Any]:
        now = self._clock()
        day = work_date(now, self._tz)
        item = self._repo.get(user.sub, day)
        if item is None or not item.get("signInAt"):
            raise ApiError(409, "NOT_SIGNED_IN", "You have not signed in today.")
        if item.get("signOutAt"):
            at = local_hhmm(item["signOutAt"], self._tz)
            raise ApiError(409, "ALREADY_SIGNED_OUT", f"You already signed out at {at}.")
        elapsed = now - parse_iso(item["signInAt"])
        minutes = max(0, int(elapsed.total_seconds() // 60))
        try:
            updated = self._repo.update_sign_out(user.sub, day, iso_utc(now), minutes)
        except ConditionFailedError:
            raise ApiError(409, "ALREADY_SIGNED_OUT", "You already signed out today.") from None
        return to_public(updated)

    def history(self, user: User, date_from: str | None, date_to: str | None) -> dict[str, Any]:
        start = _parse_date_param(date_from, "from")
        end = _parse_date_param(date_to, "to")
        today = parse_date(self._today())
        end_d = parse_date(end) if end else today
        start_d = parse_date(start) if start else end_d.replace(day=1)
        if start_d > end_d:
            raise ApiError(400, "INVALID_RANGE", "'from' must be on or before 'to'")
        if end_d - start_d >= timedelta(days=MAX_RANGE_DAYS):
            msg = f"Date range is limited to {MAX_RANGE_DAYS} days"
            raise ApiError(400, "RANGE_TOO_LARGE", msg)
        items = self._repo.list_for_user(user.sub, start_d.isoformat(), end_d.isoformat())
        return {
            "from": start_d.isoformat(),
            "to": end_d.isoformat(),
            "items": [to_public(i) for i in sorted(items, key=lambda i: i["workDate"])],
        }

    def admin_report(self, user: User, day: str | None) -> dict[str, Any]:
        if not user.is_admin:
            raise ApiError(403, "FORBIDDEN", "Admins only")
        target = _parse_date_param(day, "date") or self._today()
        items = self._repo.list_for_date(target)
        rows = sorted((to_public(i) for i in items), key=lambda r: (r["username"] or "").lower())
        return {
            "date": target,
            "present": len(rows),
            "signedOut": sum(1 for r in rows if r["status"] == "SIGNED_OUT"),
            "items": rows,
        }
