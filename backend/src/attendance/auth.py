"""Request authentication: Cognito access-token verification."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol

import jwt

from .responses import ApiError
from .service import User

MAX_TOKEN_LENGTH = 4096
_JWT_SHAPE = re.compile(r"^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")


class SigningKeySource(Protocol):
    def get_signing_key_from_jwt(self, token: str) -> Any: ...


class CachedJwks:
    """Cognito signing keys, cached per container.

    Unlike PyJWKClient, an unknown `kid` triggers at most one download per `min_refresh`
    seconds, so a flood of junk tokens can't turn into a flood of outbound HTTPS calls.
    """

    def __init__(
        self,
        url: str,
        min_refresh: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = jwt.PyJWKClient(url, cache_jwk_set=False, timeout=5)
        self._min_refresh = min_refresh
        self._clock = clock
        self._keys: dict[str, Any] = {}
        self._fetched_at: float | None = None

    def _refresh(self) -> None:
        self._fetched_at = self._clock()  # set first: a failed fetch is also rate-limited
        data = self._client.fetch_data()
        self._keys = {k.key_id: k for k in jwt.PyJWKSet.from_dict(data).keys if k.key_id}

    def get_signing_key_from_jwt(self, token: str) -> Any:
        kid = jwt.get_unverified_header(token).get("kid")
        if not kid:
            raise jwt.InvalidTokenError("token has no kid")
        stale = self._fetched_at is None or self._clock() - self._fetched_at >= self._min_refresh
        if kid not in self._keys and stale:
            self._refresh()
        key = self._keys.get(kid)
        if key is None:
            raise jwt.PyJWKClientError("unknown signing key")
        return key


# One key cache per issuer, kept for the life of the Lambda container.
_jwks_clients: dict[str, SigningKeySource] = {}


def issuer_url(region: str, user_pool_id: str) -> str:
    return f"https://cognito-idp.{region}.amazonaws.com/{user_pool_id}"


def jwks_client_for(issuer: str) -> SigningKeySource:
    if issuer not in _jwks_clients:
        _jwks_clients[issuer] = CachedJwks(f"{issuer}/.well-known/jwks.json")
    return _jwks_clients[issuer]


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
    # Cheap shape check before any parsing or key lookup.
    if len(token) > MAX_TOKEN_LENGTH or not _JWT_SHAPE.match(token):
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
