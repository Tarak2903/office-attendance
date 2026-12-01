from __future__ import annotations

import json
from collections.abc import Iterator

import boto3
import pytest
from moto import mock_aws

from attendance import config

from .conftest import REGION


@pytest.fixture(autouse=True)
def _reset() -> Iterator[None]:
    config.reset_cache()
    yield
    config.reset_cache()


def test_env_vars_take_precedence(env: None) -> None:
    ids = config.auth_ids()
    assert (ids.user_pool_id, ids.client_id) == ("ap-south-1_TESTPOOL", "test-client-id")


def test_reads_ssm_once_per_container(env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("USER_POOL_ID")
    monkeypatch.delenv("USER_POOL_CLIENT_ID")
    monkeypatch.setenv("AUTH_CONFIG_PARAM", "/proj/runtime/auth")
    with mock_aws():
        ssm = boto3.client("ssm", region_name=REGION)
        value = json.dumps({"userPoolId": "pool-from-ssm", "userPoolClientId": "client-from-ssm"})
        ssm.put_parameter(Name="/proj/runtime/auth", Type="String", Value=value)
        first = config.auth_ids()
        ssm.delete_parameter(Name="/proj/runtime/auth")
        second = config.auth_ids()  # cached; no second SSM call
    assert first == second == config.AuthIds("pool-from-ssm", "client-from-ssm")
