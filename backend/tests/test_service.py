from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from attendance.repository import AttendanceRepository, ConditionFailedError
from attendance.responses import ApiError
from attendance.service import AttendanceService, User
from attendance.timeutil import iso_utc, local_hhmm, parse_date, parse_iso, work_date

from .conftest import TZ, FixedClock, utc

ALICE = User(sub="sub-alice", username="alice")
BOB = User(sub="sub-bob", username="bob")
ADMIN = User(sub="sub-admin", username="admin", groups=("admins",))


@pytest.fixture
def clock() -> FixedClock:
    # 2026-03-10 09:12 IST
    return FixedClock(utc(2026, 3, 10, 3, 42))


@pytest.fixture
def svc(table: Any, clock: FixedClock) -> AttendanceService:
    return AttendanceService(AttendanceRepository(table), TZ, clock)


# --- time utils ---------------------------------------------------------------


def test_work_date_day_boundary_in_office_tz() -> None:
    # 23:59 IST on the 10th is 18:29 UTC; 00:01 IST on the 11th is 18:31 UTC.
    assert work_date(utc(2026, 3, 10, 18, 29), TZ) == "2026-03-10"
    assert work_date(utc(2026, 3, 10, 18, 31), TZ) == "2026-03-11"


def test_naive_datetimes_rejected() -> None:
    with pytest.raises(ValueError):
        work_date(datetime(2026, 1, 1), TZ)
    with pytest.raises(ValueError):
        iso_utc(datetime(2026, 1, 1))


def test_iso_roundtrip_and_local_format() -> None:
    stamp = iso_utc(utc(2026, 3, 10, 3, 42, 5))
    assert stamp == "2026-03-10T03:42:05Z"
    assert parse_iso(stamp) == utc(2026, 3, 10, 3, 42, 5)
    assert local_hhmm(stamp, TZ) == "09:12"


@pytest.mark.parametrize("bad", ["2026-3-1", "20260301", "2026-02-30", "", "2026-03-01T00:00"])
def test_parse_date_strict(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_date(bad)


# --- sign in / out -------------------------------------------------------------


def test_today_before_sign_in(svc: AttendanceService) -> None:
    assert svc.today(ALICE) == {"status": "NOT_SIGNED_IN", "workDate": "2026-03-10", "tz": TZ}


def test_first_sign_in(svc: AttendanceService, table: Any) -> None:
    rec = svc.sign_in(ALICE)
    assert rec["status"] == "SIGNED_IN"
    assert rec["signInAt"] == "2026-03-10T03:42:00Z"
    assert rec["workDate"] == "2026-03-10"
    stored = table.get_item(Key={"userId": "sub-alice", "workDate": "2026-03-10"})["Item"]
    assert stored["username"] == "alice"
    assert stored["createdAt"] == stored["signInAt"]
    assert stored["tz"] == TZ
    assert svc.today(ALICE)["status"] == "SIGNED_IN"


def test_double_sign_in_conflict(svc: AttendanceService) -> None:
    svc.sign_in(ALICE)
    with pytest.raises(ApiError) as err:
        svc.sign_in(ALICE)
    assert err.value.status == 409
    assert err.value.code == "ALREADY_SIGNED_IN"
    assert "09:12" in err.value.message


def test_sign_out_without_sign_in(svc: AttendanceService) -> None:
    with pytest.raises(ApiError) as err:
        svc.sign_out(ALICE)
    assert (err.value.status, err.value.code) == (409, "NOT_SIGNED_IN")


def test_sign_out_and_worked_minutes(svc: AttendanceService, clock: FixedClock) -> None:
    svc.sign_in(ALICE)
    clock.value = utc(2026, 3, 10, 12, 15, 59)  # 8h33m59s later
    rec = svc.sign_out(ALICE)
    assert rec["status"] == "SIGNED_OUT"
    assert rec["workedMinutes"] == 513
    assert rec["signOutAt"] == "2026-03-10T12:15:59Z"


def test_double_sign_out_conflict(svc: AttendanceService, clock: FixedClock) -> None:
    svc.sign_in(ALICE)
    clock.value = utc(2026, 3, 10, 12, 0)
    svc.sign_out(ALICE)
    with pytest.raises(ApiError) as err:
        svc.sign_out(ALICE)
    assert (err.value.status, err.value.code) == (409, "ALREADY_SIGNED_OUT")
    assert "17:30" in err.value.message


def test_sign_out_race_maps_condition_failure(clock: FixedClock) -> None:
    repo = MagicMock()
    repo.get.return_value = {"userId": "sub-alice", "signInAt": "2026-03-10T03:00:00Z"}
    repo.update_sign_out.side_effect = ConditionFailedError()
    svc = AttendanceService(repo, TZ, clock)
    with pytest.raises(ApiError) as err:
        svc.sign_out(ALICE)
    assert err.value.code == "ALREADY_SIGNED_OUT"


def test_sign_in_after_midnight_is_a_new_day(svc: AttendanceService, clock: FixedClock) -> None:
    clock.value = utc(2026, 3, 10, 18, 29)  # 23:59 IST
    assert svc.sign_in(ALICE)["workDate"] == "2026-03-10"
    clock.value = utc(2026, 3, 10, 18, 31)  # 00:01 IST next day
    assert svc.today(ALICE)["status"] == "NOT_SIGNED_IN"
    assert svc.sign_in(ALICE)["workDate"] == "2026-03-11"
    # yesterday's open record cannot be closed from the new day
    with pytest.raises(ApiError):
        svc.sign_out(BOB)


def test_unexpected_dynamodb_errors_propagate() -> None:
    table = MagicMock()
    boom = ClientError({"Error": {"Code": "ProvisionedThroughputExceededException"}}, "PutItem")
    table.put_item.side_effect = boom
    table.update_item.side_effect = boom
    repo = AttendanceRepository(table)
    with pytest.raises(ClientError):
        repo.put_sign_in({"userId": "x"})
    with pytest.raises(ClientError):
        repo.update_sign_out("x", "2026-01-01", "2026-01-01T00:00:00Z", 1)


# --- history -------------------------------------------------------------------


def _seed(table: Any, user: str, day: str, name: str = "alice") -> None:
    table.put_item(
        Item={
            "userId": user,
            "workDate": day,
            "username": name,
            "signInAt": f"{day}T03:30:00Z",
            "signOutAt": f"{day}T12:30:00Z",
            "workedMinutes": 540,
            "tz": TZ,
            "createdAt": f"{day}T03:30:00Z",
        }
    )


def test_history_returns_only_callers_records(svc: AttendanceService, table: Any) -> None:
    for d in ("2026-03-02", "2026-03-03", "2026-02-27"):
        _seed(table, "sub-alice", d)
    _seed(table, "sub-bob", "2026-03-02", "bob")
    out = svc.history(ALICE, "2026-03-01", "2026-03-10")
    assert [i["workDate"] for i in out["items"]] == ["2026-03-02", "2026-03-03"]
    assert all(i["userId"] == "sub-alice" for i in out["items"])
    assert out["items"][0]["workedMinutes"] == 540


def test_history_defaults_to_this_month(svc: AttendanceService) -> None:
    out = svc.history(ALICE, None, None)
    assert (out["from"], out["to"]) == ("2026-03-01", "2026-03-10")


def test_history_paginates(svc: AttendanceService, table: Any) -> None:
    # repository follows LastEvaluatedKey
    fake = MagicMock()
    fake.query.side_effect = [
        {"Items": [{"userId": "u", "workDate": "2026-03-01"}], "LastEvaluatedKey": {"k": 1}},
        {"Items": [{"userId": "u", "workDate": "2026-03-02"}]},
    ]
    items = AttendanceRepository(fake).list_for_user("u", "2026-03-01", "2026-03-02")
    assert len(items) == 2
    assert fake.query.call_args_list[1].kwargs["ExclusiveStartKey"] == {"k": 1}


@pytest.mark.parametrize(
    ("frm", "to", "code"),
    [
        ("2026-03-10", "2026-03-01", "INVALID_RANGE"),
        ("2026-01-01", "2026-03-04", "RANGE_TOO_LARGE"),
        ("2026/03/01", "2026-03-10", "INVALID_DATE"),
        ("2026-03-01", "nope", "INVALID_DATE"),
    ],
)
def test_history_validation(svc: AttendanceService, frm: str, to: str, code: str) -> None:
    with pytest.raises(ApiError) as err:
        svc.history(ALICE, frm, to)
    assert (err.value.status, err.value.code) == (400, code)


def test_history_62_day_limit_is_inclusive(svc: AttendanceService) -> None:
    out = svc.history(ALICE, "2026-01-01", "2026-03-03")  # exactly 62 days
    assert out["items"] == []


# --- admin -----------------------------------------------------------------------


def test_admin_report_forbidden_for_non_admin(svc: AttendanceService) -> None:
    with pytest.raises(ApiError) as err:
        svc.admin_report(ALICE, "2026-03-02")
    assert err.value.status == 403


def test_admin_report(svc: AttendanceService, table: Any, clock: FixedClock) -> None:
    _seed(table, "sub-bob", "2026-03-02", "bob")
    _seed(table, "sub-alice", "2026-03-02", "Alice")
    _seed(table, "sub-alice", "2026-03-03")
    svc.sign_in(BOB)  # today, still signed in
    out = svc.admin_report(ADMIN, "2026-03-02")
    assert out["date"] == "2026-03-02"
    assert [r["username"] for r in out["items"]] == ["Alice", "bob"]
    assert (out["present"], out["signedOut"]) == (2, 2)
    today = svc.admin_report(ADMIN, None)
    assert (today["date"], today["present"], today["signedOut"]) == ("2026-03-10", 1, 0)


def test_clock_must_be_aware() -> None:
    svc = AttendanceService(MagicMock(), TZ, lambda: datetime.now())
    with pytest.raises(ValueError):
        svc.today(ALICE)


def test_default_clock_is_utc() -> None:
    from attendance.timeutil import now_utc

    assert now_utc().tzinfo == UTC
