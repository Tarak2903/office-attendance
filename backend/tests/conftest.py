from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any

import boto3
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from moto import mock_aws

from attendance import auth, repository

REGION = "ap-south-1"
POOL_ID = "ap-south-1_TESTPOOL"
CLIENT_ID = "test-client-id"
ORIGIN_SECRET = "test-origin-secret"
TABLE = "Attendance-test"
TZ = "Asia/Kolkata"
ISSUER = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL_ID}"
KID = "test-kid"


class FixedClock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in {
        "AWS_REGION": REGION,
        "AWS_DEFAULT_REGION": REGION,
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "TABLE_NAME": TABLE,
        "OFFICE_TZ": TZ,
        "USER_POOL_ID": POOL_ID,
        "USER_POOL_CLIENT_ID": CLIENT_ID,
        "ORIGIN_VERIFY_SECRET": ORIGIN_SECRET,
    }.items():
        monkeypatch.setenv(key, value)


@pytest.fixture
def table(env: None) -> Iterator[Any]:
    repository.reset_cache()
    with mock_aws():
        ddb = boto3.resource("dynamodb", region_name=REGION)
        t = ddb.create_table(
            TableName=TABLE,
            KeySchema=[
                {"AttributeName": "userId", "KeyType": "HASH"},
                {"AttributeName": "workDate", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "userId", "AttributeType": "S"},
                {"AttributeName": "workDate", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "byDate",
                    "KeySchema": [
                        {"AttributeName": "workDate", "KeyType": "HASH"},
                        {"AttributeName": "userId", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                    "ProvisionedThroughput": {"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
                }
            ],
            ProvisionedThroughput={"ReadCapacityUnits": 5, "WriteCapacityUnits": 5},
        )
        yield t
    repository.reset_cache()


@pytest.fixture(scope="session")
def rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJwks:
    """Stands in for PyJWKClient: serves our locally generated public key."""

    def __init__(self, private_key: rsa.RSAPrivateKey) -> None:
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
        jwk.update({"kid": KID, "alg": "RS256", "use": "sig"})
        self._jwks = jwt.PyJWKSet.from_dict({"keys": [jwk]})

    def get_signing_key_from_jwt(self, token: str) -> Any:
        kid = jwt.get_unverified_header(token).get("kid")
        for key in self._jwks.keys:
            if key.key_id == kid:
                return key
        raise jwt.PyJWKClientError("no matching key")


@pytest.fixture
def jwks(rsa_key: rsa.RSAPrivateKey) -> Iterator[FakeJwks]:
    fake = FakeJwks(rsa_key)
    auth._jwks_clients[ISSUER] = fake
    yield fake
    auth._jwks_clients.clear()


TokenFactory = Callable[..., str]


@pytest.fixture
def make_token(rsa_key: rsa.RSAPrivateKey, jwks: FakeJwks) -> TokenFactory:
    def _make(
        sub: str = "user-sub-1",
        username: str = "alice",
        groups: list[str] | None = None,
        token_use: str = "access",
        client_id: str = CLIENT_ID,
        issuer: str = ISSUER,
        exp_delta: int = 3600,
        key: rsa.RSAPrivateKey | None = None,
        kid: str = KID,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "sub": sub,
            "username": username,
            "token_use": token_use,
            "client_id": client_id,
            "iss": issuer,
            "iat": now,
            "exp": now + exp_delta,
        }
        if groups is not None:
            claims["cognito:groups"] = groups
        return jwt.encode(claims, key or rsa_key, algorithm="RS256", headers={"kid": kid})

    return _make


def make_event(
    method: str,
    path: str,
    token: str | None = None,
    origin: str | None = ORIGIN_SECRET,
    query: dict[str, str] | None = None,
    body: str | None = None,
) -> dict[str, Any]:
    headers: dict[str, str] = {}
    if origin is not None:
        headers["X-Origin-Verify"] = origin
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return {
        "version": "2.0",
        "rawPath": path,
        "headers": headers,
        "queryStringParameters": query,
        "body": body,
        "requestContext": {"http": {"method": method, "path": path}},
    }


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)
