"""Lambda entry point and a tiny router for the Function URL (payload format 2.0)."""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from typing import Any

from .auth import check_origin, verify_access_token
from .config import auth_ids
from .repository import AttendanceRepository
from .responses import ApiError, error_response, json_response
from .service import AttendanceService, User

logger = logging.getLogger("attendance")
logger.setLevel(logging.INFO)

Route = Callable[[AttendanceService, User, dict[str, str]], tuple[int, Any]]


def _today(svc: AttendanceService, user: User, query: dict[str, str]) -> tuple[int, Any]:
    return 200, svc.today(user)


def _sign_in(svc: AttendanceService, user: User, query: dict[str, str]) -> tuple[int, Any]:
    return 201, svc.sign_in(user)


def _sign_out(svc: AttendanceService, user: User, query: dict[str, str]) -> tuple[int, Any]:
    return 200, svc.sign_out(user)


def _history(svc: AttendanceService, user: User, query: dict[str, str]) -> tuple[int, Any]:
    return 200, svc.history(user, query.get("from"), query.get("to"))


def _admin(svc: AttendanceService, user: User, query: dict[str, str]) -> tuple[int, Any]:
    return 200, svc.admin_report(user, query.get("date"))


ROUTES: dict[tuple[str, str], Route] = {
    ("GET", "/api/attendance/today"): _today,
    ("POST", "/api/attendance/sign-in"): _sign_in,
    ("POST", "/api/attendance/sign-out"): _sign_out,
    ("GET", "/api/attendance/history"): _history,
    ("GET", "/api/admin/attendance"): _admin,
}
_KNOWN_PATHS = {path for _, path in ROUTES}


def _env(name: str) -> str:
    return os.environ.get(name, "")


def _service() -> AttendanceService:
    repo = AttendanceRepository.from_table_name(_env("TABLE_NAME"))
    return AttendanceService(repo, _env("OFFICE_TZ") or "Asia/Kolkata")


def _log(**fields: Any) -> None:
    logger.info(json.dumps(fields, separators=(",", ":")))


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    started = time.perf_counter()
    http = (event.get("requestContext") or {}).get("http") or {}
    method = str(http.get("method", "")).upper()
    path = str(event.get("rawPath") or http.get("path") or "")
    if len(path) > 1:
        path = path.rstrip("/")
    headers = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}
    query = {str(k): str(v) for k, v in (event.get("queryStringParameters") or {}).items()}
    username: str | None = None

    try:
        check_origin(headers, _env("ORIGIN_VERIFY_SECRET"))
        ids = auth_ids()
        user = verify_access_token(headers, _env("AWS_REGION"), ids.user_pool_id, ids.client_id)
        username = user.username
        route = ROUTES.get((method, path))
        if route is None:
            if path in _KNOWN_PATHS:
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed")
            raise ApiError(404, "NOT_FOUND", "Not found")
        status, body = route(_service(), user, query)
        response = json_response(status, body)
    except ApiError as err:
        response = error_response(err.status, err.code, err.message)
    except Exception:
        logger.exception("unhandled error")
        response = error_response(500, "INTERNAL", "Something went wrong. Please try again.")

    _log(
        method=method,
        path=path,
        status=response["statusCode"],
        user=username,
        ms=round((time.perf_counter() - started) * 1000, 1),
    )
    return response
