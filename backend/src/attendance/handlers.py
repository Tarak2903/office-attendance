"""Lambda entry point and a tiny router for the Function URL (payload format 2.0)."""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import boto3

from .admin_users import UserAdmin
from .auth import verify_access_token
from .repository import AttendanceRepository
from .responses import ApiError, error_response, json_response
from .service import AttendanceService, User

logger = logging.getLogger("attendance")
logger.setLevel(logging.INFO)

MAX_BODY_BYTES = 4096


@dataclass
class Request:
    user: User
    query: dict[str, str]
    raw_body: str = ""

    def json(self) -> dict[str, Any]:
        if len(self.raw_body) > MAX_BODY_BYTES:
            raise ApiError(413, "BODY_TOO_LARGE", "Request body is too large")
        if not self.raw_body.strip():
            return {}
        try:
            data = json.loads(self.raw_body)
        except ValueError:
            raise ApiError(400, "INVALID_BODY", "Request body must be valid JSON") from None
        if not isinstance(data, dict):
            raise ApiError(400, "INVALID_BODY", "Request body must be a JSON object")
        return data


Route = Callable[[Request], tuple[int, Any]]


def _today(r: Request) -> tuple[int, Any]:
    return 200, _service().today(r.user)


def _sign_in(r: Request) -> tuple[int, Any]:
    return 201, _service().sign_in(r.user)


def _sign_out(r: Request) -> tuple[int, Any]:
    return 200, _service().sign_out(r.user)


def _history(r: Request) -> tuple[int, Any]:
    return 200, _service().history(r.user, r.query.get("from"), r.query.get("to"))


def _admin(r: Request) -> tuple[int, Any]:
    return 200, _service().admin_report(r.user, r.query.get("date"))


def _list_users(r: Request) -> tuple[int, Any]:
    return 200, _user_admin().list_users(r.user)


def _create_user(r: Request) -> tuple[int, Any]:
    return 201, _user_admin().create_user(r.user, r.json())


def _resend_invite(r: Request) -> tuple[int, Any]:
    return 200, _user_admin().resend_invite(r.user, r.json())


def _reset_mfa(r: Request) -> tuple[int, Any]:
    return 200, _user_admin().reset_mfa(r.user, r.json())


ROUTES: dict[tuple[str, str], Route] = {
    ("GET", "/api/attendance/today"): _today,
    ("POST", "/api/attendance/sign-in"): _sign_in,
    ("POST", "/api/attendance/sign-out"): _sign_out,
    ("GET", "/api/attendance/history"): _history,
    ("GET", "/api/admin/attendance"): _admin,
    ("GET", "/api/admin/users"): _list_users,
    ("POST", "/api/admin/users"): _create_user,
    ("POST", "/api/admin/users/resend-invite"): _resend_invite,
    ("POST", "/api/admin/users/reset-mfa"): _reset_mfa,
}
_KNOWN_PATHS = {path for _, path in ROUTES}


def _env(name: str) -> str:
    return os.environ.get(name, "")


def _service() -> AttendanceService:
    repo = AttendanceRepository.from_table_name(_env("TABLE_NAME"))
    return AttendanceService(repo, _env("OFFICE_TZ") or "Asia/Kolkata")


def _user_admin() -> UserAdmin:
    return UserAdmin(boto3.client("cognito-idp"), _env("USER_POOL_ID"))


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
        user = verify_access_token(
            headers, _env("AWS_REGION"), _env("USER_POOL_ID"), _env("USER_POOL_CLIENT_ID")
        )
        username = user.username
        route = ROUTES.get((method, path))
        if route is None:
            if path in _KNOWN_PATHS:
                raise ApiError(405, "METHOD_NOT_ALLOWED", "Method not allowed")
            raise ApiError(404, "NOT_FOUND", "Not found")
        body_text = event.get("body") or ""
        if event.get("isBase64Encoded"):
            try:
                body_text = base64.b64decode(body_text, validate=True).decode("utf-8", "replace")
            except ValueError:
                raise ApiError(400, "INVALID_BODY", "Request body is not valid") from None
        status, body = route(Request(user, query, body_text))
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
