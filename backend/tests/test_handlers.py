from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from attendance import auth, handlers
from attendance.responses import json_response

from .conftest import CLIENT_ID, ISSUER, TokenFactory, make_event


def call(event: dict[str, Any]) -> tuple[int, Any]:
    resp = handlers.handler(event, None)
    assert resp["headers"]["Content-Type"] == "application/json"
    assert resp["headers"]["Cache-Control"] == "no-store"
    return resp["statusCode"], json.loads(resp["body"])


# --- origin header ---------------------------------------------------------------


@pytest.mark.parametrize("origin", [None, "", "wrong-secret"])
def test_missing_or_bad_origin_header_is_403(
    table: Any, make_token: TokenFactory, origin: str | None
) -> None:
    status, body = call(make_event("GET", "/api/attendance/today", make_token(), origin=origin))
    assert status == 403
    assert body == {"error": {"code": "FORBIDDEN", "message": "Forbidden"}}


def test_origin_rejected_when_secret_not_configured(
    table: Any, make_token: TokenFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ORIGIN_VERIFY_SECRET", "")
    status, _ = call(make_event("GET", "/api/attendance/today", make_token(), origin=""))
    assert status == 403


# --- token verification --------------------------------------------------------------


def test_missing_token_is_401(table: Any, jwks: Any) -> None:
    status, body = call(make_event("GET", "/api/attendance/today"))
    assert status == 401
    assert body["error"]["code"] == "UNAUTHORIZED"


def test_non_bearer_scheme_is_401(table: Any, make_token: TokenFactory) -> None:
    event = make_event("GET", "/api/attendance/today")
    event["headers"]["Authorization"] = f"Basic {make_token()}"
    assert call(event)[0] == 401


@pytest.mark.parametrize(
    "kwargs",
    [
        {"exp_delta": -60},
        {"client_id": "some-other-client"},
        {"token_use": "id"},
        {"issuer": "https://cognito-idp.ap-south-1.amazonaws.com/other_pool"},
        {"kid": "unknown-kid"},
    ],
    ids=["expired", "wrong-client", "id-token", "wrong-issuer", "unknown-kid"],
)
def test_invalid_tokens_are_401(table: Any, make_token: TokenFactory, kwargs: dict) -> None:
    status, _ = call(make_event("GET", "/api/attendance/today", make_token(**kwargs)))
    assert status == 401


def test_token_signed_by_other_key_is_401(table: Any, make_token: TokenFactory) -> None:
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    status, _ = call(make_event("GET", "/api/attendance/today", make_token(key=other)))
    assert status == 401


def test_hs256_token_is_rejected(table: Any, jwks: Any) -> None:
    token = jwt.encode(
        {"sub": "x", "token_use": "access", "client_id": CLIENT_ID, "iss": ISSUER, "exp": 9e9},
        "x" * 32,
        algorithm="HS256",
        headers={"kid": "test-kid"},
    )
    assert call(make_event("GET", "/api/attendance/today", token))[0] == 401


def test_valid_token_is_200(table: Any, make_token: TokenFactory) -> None:
    status, body = call(make_event("GET", "/api/attendance/today", make_token()))
    assert status == 200
    assert body["status"] == "NOT_SIGNED_IN"


def test_malformed_groups_claim_ignored(table: Any, make_token: TokenFactory) -> None:
    token = make_token(groups="admins")  # type: ignore[arg-type]
    status, _ = call(make_event("GET", "/api/admin/attendance", token))
    assert status == 403


# --- routes ------------------------------------------------------------------------


def test_full_day_flow(table: Any, make_token: TokenFactory) -> None:
    token = make_token()
    assert call(make_event("POST", "/api/attendance/sign-in", token))[0] == 201
    status, body = call(make_event("POST", "/api/attendance/sign-in", token))
    assert (status, body["error"]["code"]) == (409, "ALREADY_SIGNED_IN")
    status, body = call(make_event("POST", "/api/attendance/sign-out", token))
    assert (status, body["status"]) == (200, "SIGNED_OUT")
    assert call(make_event("POST", "/api/attendance/sign-out", token))[0] == 409
    status, body = call(make_event("GET", "/api/attendance/history", token))
    assert status == 200
    assert len(body["items"]) == 1


def test_sign_out_without_sign_in_is_409(table: Any, make_token: TokenFactory) -> None:
    status, body = call(make_event("POST", "/api/attendance/sign-out", make_token()))
    assert (status, body["error"]["code"]) == (409, "NOT_SIGNED_IN")


def test_identity_comes_from_claims_not_body_or_query(
    table: Any, make_token: TokenFactory
) -> None:
    token = make_token(sub="real-sub", username="alice")
    event = make_event(
        "POST",
        "/api/attendance/sign-in",
        token,
        query={"userId": "victim-sub", "username": "mallory"},
        body=json.dumps({"userId": "victim-sub", "username": "mallory"}),
    )
    status, body = call(event)
    assert status == 201
    assert (body["userId"], body["username"]) == ("real-sub", "alice")
    assert table.scan()["Items"][0]["userId"] == "real-sub"


def test_history_query_validation(table: Any, make_token: TokenFactory) -> None:
    event = make_event(
        "GET",
        "/api/attendance/history",
        make_token(),
        query={"from": "2026-01-01", "to": "2026-06-01"},
    )
    status, body = call(event)
    assert (status, body["error"]["code"]) == (400, "RANGE_TOO_LARGE")


def test_admin_route_403_for_regular_user(table: Any, make_token: TokenFactory) -> None:
    status, body = call(make_event("GET", "/api/admin/attendance", make_token()))
    assert (status, body["error"]["code"]) == (403, "FORBIDDEN")


def test_admin_route_200_for_admin(table: Any, make_token: TokenFactory) -> None:
    call(make_event("POST", "/api/attendance/sign-in", make_token(sub="u1", username="bob")))
    admin = make_token(sub="a1", username="boss", groups=["admins"])
    status, body = call(make_event("GET", "/api/admin/attendance", admin))
    assert status == 200
    assert body["present"] == 1
    assert body["items"][0]["username"] == "bob"


def test_unknown_path_404_and_wrong_method_405(table: Any, make_token: TokenFactory) -> None:
    token = make_token()
    assert call(make_event("GET", "/api/nope", token))[0] == 404
    assert call(make_event("DELETE", "/api/attendance/today", token))[0] == 405
    assert call(make_event("GET", "/api/attendance/today/", token))[0] == 200


def test_unauthenticated_unknown_path_is_401_not_404(table: Any, jwks: Any) -> None:
    assert call(make_event("GET", "/api/nope"))[0] == 401


def test_unhandled_error_is_500_without_details(
    table: Any, make_token: TokenFactory, caplog: pytest.LogCaptureFixture
) -> None:
    with patch.object(handlers, "_service", side_effect=RuntimeError("db exploded secret")):
        status, body = call(make_event("GET", "/api/attendance/today", make_token()))
    assert status == 500
    assert body["error"]["code"] == "INTERNAL"
    assert "exploded" not in json.dumps(body)


def test_logs_never_contain_tokens(
    table: Any, make_token: TokenFactory, caplog: pytest.LogCaptureFixture
) -> None:
    token = make_token()
    with caplog.at_level("INFO", logger="attendance"):
        call(make_event("GET", "/api/attendance/today", token))
    assert token not in caplog.text
    assert "test-origin-secret" not in caplog.text
    line = json.loads(caplog.records[-1].getMessage())
    assert (line["status"], line["user"]) == (200, "alice")


def test_decimal_serialisation() -> None:
    from decimal import Decimal

    body = json.loads(json_response(200, {"a": Decimal("5"), "b": Decimal("1.5")})["body"])
    assert body == {"a": 5, "b": 1.5}
    with pytest.raises(TypeError):
        json_response(200, {"x": object()})


def test_real_jwks_client_is_cached_per_issuer() -> None:
    auth._jwks_clients.clear()
    first = auth.jwks_client_for(ISSUER)
    assert isinstance(first, jwt.PyJWKClient)
    assert auth.jwks_client_for(ISSUER) is first
    auth._jwks_clients.clear()
