"""Request authentication: CloudFront origin header + Cognito access-token verification."""

from __future__ import annotations

import hmac
from collections.abc import Mapping
from typing import Any, Protocol

import jwt

from .responses import ApiError
from .service import User


class SigningKeySource(Protocol):
    def get_signing_key_from_jwt(self, token: str) -> Any: ...


# One JWKS client per issuer, kept for the life of the Lambda container.
_jwks_clients: dict[str, SigningKeySource] = {}


def issuer_url(region: str, user_pool_id: str) -> str:
    return f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"


def jwks_client_for(issuer: str) -> SigningKeySource:
    if issuer not in _jwks_clients:
        _jwks_clients[issuer] = jwt.PyJWKClient(
            f"{issuer}/.well-known/jwks.json", cache_keys=True, lifespan=3600, timeout=5
        )
    return _jwks_clients[issuer]


def check_origin(headers: Mapping[str, str], expected: str) -> None:
    """Reject anything that did not come through our CloudFront distribution."""
    supplied = headers.get("x-origin-verify", "")
    if not expected or not hmac.compare_digest(supplied.encode(), expected.encode()):
        raise ApiError(403, "FORBIDDEN", "Forbidden")


def _unauthorized() -> ApiError:
    return ApiError(401, "UNAUTHORIZED", "Missing or invalid access token")


def verify_access_token(
    headers: Mapping[str, str], region: str, user_pool_id: str, client_id: str
) -> User:
    auth = headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized()

    issuer = issuer_url(region, user_pool_id)
    try:
        key = jwks_client_for(issuer).get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=issuer,
            options={
                "require": ["exp", "iat", "iss", "sub", "token_use", "client_id"],
                "verify_aud": False,  # access tokens carry client_id, not aud
            },
        )
    except jwt.PyJWTError:
        raise _unauthorized() from None

    if claims.get("token_use") != "access" or claims.get("client_id") != client_id:
        raise _unauthorized()

    groups = claims.get("cognito:groups") or []
    if not isinstance(groups, list):
        groups = []
    return User(
        sub=str(claims["sub"]),
        username=str(claims.get("username") or claims["sub"]),
        groups=tuple(str(g) for g in groups),
    )
