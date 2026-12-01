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
    line = json.loads(caplog.records[-1].getMessage())
    assert (line["status"], line["user"]) == (200, "alice")


def test_decimal_serialisation() -> None:
    from decimal import Decimal

    body = json.loads(json_response(200, {"a": Decimal("5"), "b": Decimal("1.5")})["body"])
    assert body == {"a": 5, "b": 1.5}
    with pytest.raises(TypeError):
        json_response(200, {"x": object()})


def test_key_cache_is_created_once_per_issuer() -> None:
    auth._jwks_clients.clear()
    first = auth.jwks_client_for(ISSUER)
    assert isinstance(first, auth.CachedJwks)
    assert auth.jwks_client_for(ISSUER) is first
    auth._jwks_clients.clear()


@pytest.mark.parametrize(
    "token",
    ["not-a-jwt", "a.b", "a.b.c.d", "a.b.c!", "a." + "b" * 5000 + ".c"],
    ids=["no-dots", "two-parts", "four-parts", "bad-chars", "oversized"],
)
def test_malformed_tokens_rejected_before_key_lookup(table: Any, token: str) -> None:
    class Exploding:
        def get_signing_key_from_jwt(self, token: str) -> Any:
            raise AssertionError("key lookup must not happen for malformed tokens")

    auth._jwks_clients[ISSUER] = Exploding()
    try:
        assert call(make_event("GET", "/api/attendance/today", token))[0] == 401
    finally:
        auth._jwks_clients.clear()


class TestCachedJwks:
    """Unknown key ids must not trigger a download per request."""

    @pytest.fixture
    def setup(self, rsa_key: rsa.RSAPrivateKey, monkeypatch: pytest.MonkeyPatch):
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(rsa_key.public_key()))
        jwk.update({"kid": "k1", "alg": "RS256", "use": "sig"})
        now = [1000.0]
        cache = auth.CachedJwks("https://example.invalid/jwks.json", clock=lambda: now[0])
        fetches: list[int] = []

        def fake_fetch() -> dict:
            fetches.append(1)
            return {"keys": [jwk]}

        monkeypatch.setattr(cache._client, "fetch_data", fake_fetch)

        def token(kid: str | None) -> str:
            headers = {"kid": kid} if kid else {}
            return jwt.encode({"sub": "x"}, rsa_key, algorithm="RS256", headers=headers)

        return cache, fetches, now, token

    def test_known_kid_fetches_once(self, setup) -> None:
        cache, fetches, _, token = setup
        assert cache.get_signing_key_from_jwt(token("k1")).key_id == "k1"
        assert cache.get_signing_key_from_jwt(token("k1")).key_id == "k1"
        assert len(fetches) == 1

    def test_unknown_kid_refetch_is_rate_limited(self, setup) -> None:
        cache, fetches, now, token = setup
        cache.get_signing_key_from_jwt(token("k1"))
        for _ in range(50):
            with pytest.raises(jwt.PyJWKClientError):
                cache.get_signing_key_from_jwt(token("rotated"))
        assert len(fetches) == 1  # no download storm
        now[0] += 301  # after the refresh window, one more download is allowed
        with pytest.raises(jwt.PyJWKClientError):
            cache.get_signing_key_from_jwt(token("rotated"))
        assert len(fetches) == 2

    def test_token_without_kid_rejected(self, setup) -> None:
        cache, fetches, _, token = setup
        with pytest.raises(jwt.InvalidTokenError):
            cache.get_signing_key_from_jwt(token(None))
        assert fetches == []
