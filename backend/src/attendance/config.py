"""Cognito IDs the Lambda needs to verify tokens.

They come from env vars when set (tests, local runs). In AWS they are read once per container
from an SSM Standard parameter written by the stack. Reading them from SSM breaks a
CloudFormation cycle: the user pool's invite email references the CloudFront URL, CloudFront
references the Function URL, and the function would otherwise reference the user pool.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass

import boto3


@dataclass(frozen=True)
class AuthIds:
    user_pool_id: str
    client_id: str


_cached: AuthIds | None = None


def auth_ids() -> AuthIds:
    global _cached
    pool = os.environ.get("USER_POOL_ID", "")
    client = os.environ.get("USER_POOL_CLIENT_ID", "")
    if pool and client:
        return AuthIds(pool, client)
    if _cached is None:
        name = os.environ["AUTH_CONFIG_PARAM"]
        raw = boto3.client("ssm").get_parameter(Name=name)["Parameter"]["Value"]
        data = json.loads(raw)
        _cached = AuthIds(str(data["userPoolId"]), str(data["userPoolClientId"]))
    return _cached


def reset_cache() -> None:
    global _cached
    _cached = None
