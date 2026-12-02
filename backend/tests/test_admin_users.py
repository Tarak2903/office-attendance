from __future__ import annotations

import base64
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from attendance import handlers
from attendance.admin_users import UserAdmin
from attendance.responses import ApiError
from attendance.service import User

from .conftest import TokenFactory, make_event
from .test_handlers import call

ADMIN = User(sub="a1", username="boss", groups=("admins",))
EMPLOYEE = User(sub="u1", username="alice")


class ClientError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


def cognito_user(name: str, status: str = "CONFIRMED") -> dict[str, Any]:
    return {
        "Username": name,
        "UserStatus": status,
        "Enabled": True,
        "UserCreateDate": datetime(2026, 12, 1, tzinfo=UTC),
        "Attributes": [{"Name": "email", "Value": f"{name}@example.com"}],
    }


@pytest.fixture
def client() -> MagicMock:
    c = MagicMock()
    c.list_users_in_group.return_value = {"Users": [{"Username": "boss"}]}
    c.list_users.return_value = {"Users": [cognito_user("zed"), cognito_user("Boss")]}
    c.admin_create_user.return_value = {"User": cognito_user("bob", "FORCE_CHANGE_PASSWORD")}
    c.admin_get_user.return_value = cognito_user("bob", "FORCE_CHANGE_PASSWORD")
    return c


@pytest.fixture
def admin(client: MagicMock) -> UserAdmin:
    return UserAdmin(client, "pool-1")


# --- authorisation ---------------------------------------------------------------------


@pytest.mark.parametrize("op", ["list_users", "create_user", "resend_invite", "reset_mfa"])
def test_non_admin_is_forbidden_and_touches_nothing(
    admin: UserAdmin, client: MagicMock, op: str
) -> None:
    args = () if op == "list_users" else ({"username": "bob", "email": "b@x.io"},)
    with pytest.raises(ApiError) as err:
        getattr(admin, op)(EMPLOYEE, *args)
    assert err.value.status == 403
    assert client.method_calls == []


# --- list ------------------------------------------------------------------------------


def test_list_users_sorted_with_admin_flag(admin: UserAdmin) -> None:
    out = admin.list_users(ADMIN)["items"]
    assert [u["username"] for u in out] == ["Boss", "zed"]
    assert out[0]["email"] == "Boss@example.com"
    assert out[0]["isAdmin"] is False  # exact username match only ("Boss" != "boss")
    assert out[0]["createdAt"].startswith("2026-12-01")


def test_list_users_follows_pagination(admin: UserAdmin, client: MagicMock) -> None:
    client.list_users.side_effect = [
        {"Users": [cognito_user("a")], "PaginationToken": "t"},
        {"Users": [cognito_user("b")]},
    ]
    client.list_users_in_group.side_effect = [
        {"Users": [{"Username": "a"}], "NextToken": "n"},
        {"Users": []},
    ]
    out = admin.list_users(ADMIN)["items"]
    assert [(u["username"], u["isAdmin"]) for u in out] == [("a", True), ("b", False)]


# --- create ----------------------------------------------------------------------------


def test_create_user_emails_invite(admin: UserAdmin, client: MagicMock) -> None:
    out = admin.create_user(ADMIN, {"username": "bob", "email": " bob@example.com "})
    kwargs = client.admin_create_user.call_args.kwargs
    assert kwargs["DesiredDeliveryMediums"] == ["EMAIL"]
    assert {"Name": "email", "Value": "bob@example.com"} in kwargs["UserAttributes"]
    client.admin_add_user_to_group.assert_not_called()
    assert out["username"] == "bob"
    assert out["isAdmin"] is False


def test_create_admin_adds_group(admin: UserAdmin, client: MagicMock) -> None:
    out = admin.create_user(ADMIN, {"username": "bob", "email": "b@x.io", "isAdmin": True})
    client.admin_add_user_to_group.assert_called_once_with(
        UserPoolId="pool-1", Username="bob", GroupName="admins"
    )
    assert out["isAdmin"] is True


def test_is_admin_must_be_literal_true(admin: UserAdmin, client: MagicMock) -> None:
    admin.create_user(ADMIN, {"username": "bob", "email": "b@x.io", "isAdmin": "yes"})
    client.admin_add_user_to_group.assert_not_called()


@pytest.mark.parametrize(
    "username", [None, 5, "", "a", "-bob", "bo b", "x" * 65, "a@b.com", "../x"]
)
def test_create_rejects_bad_username(admin: UserAdmin, client: MagicMock, username: Any) -> None:
    with pytest.raises(ApiError) as err:
        admin.create_user(ADMIN, {"username": username, "email": "b@x.io"})
    assert (err.value.status, err.value.code) == (400, "INVALID_USERNAME")
    client.admin_create_user.assert_not_called()


@pytest.mark.parametrize("email", [None, 5, "", "nope", "a@b", "a b@c.io", "a@@c.io"])
def test_create_rejects_bad_email(admin: UserAdmin, client: MagicMock, email: Any) -> None:
    with pytest.raises(ApiError) as err:
        admin.create_user(ADMIN, {"username": "bob", "email": email})
    assert (err.value.status, err.value.code) == (400, "INVALID_EMAIL")


def test_create_existing_user_is_409(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_create_user.side_effect = ClientError("UsernameExistsException")
    with pytest.raises(ApiError) as err:
        admin.create_user(ADMIN, {"username": "bob", "email": "b@x.io"})
    assert (err.value.status, err.value.code) == (409, "USER_EXISTS")


def test_create_cognito_rejection_is_400(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_create_user.side_effect = ClientError("InvalidParameterException")
    with pytest.raises(ApiError) as err:
        admin.create_user(ADMIN, {"username": "bob", "email": "b@x.io"})
    assert err.value.status == 400


def test_create_unexpected_error_propagates(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_create_user.side_effect = ClientError("InternalErrorException")
    with pytest.raises(ClientError):
        admin.create_user(ADMIN, {"username": "bob", "email": "b@x.io"})


# --- resend ----------------------------------------------------------------------------


def test_resend_invite(admin: UserAdmin, client: MagicMock) -> None:
    assert admin.resend_invite(ADMIN, {"username": "bob"}) == {"username": "bob", "resent": True}
    assert client.admin_create_user.call_args.kwargs["MessageAction"] == "RESEND"


def test_resend_refused_for_active_user(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_get_user.return_value = cognito_user("bob", "CONFIRMED")
    with pytest.raises(ApiError) as err:
        admin.resend_invite(ADMIN, {"username": "bob"})
    assert err.value.status == 409
    client.admin_create_user.assert_not_called()


def test_resend_unknown_user_is_404(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_get_user.side_effect = ClientError("UserNotFoundException")
    with pytest.raises(ApiError) as err:
        admin.resend_invite(ADMIN, {"username": "ghost"})
    assert err.value.status == 404


def test_lookup_unexpected_error_propagates(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_get_user.side_effect = ClientError("TooManyRequestsException")
    with pytest.raises(ClientError):
        admin.resend_invite(ADMIN, {"username": "bob"})


# --- reset MFA -------------------------------------------------------------------------


def test_reset_mfa_runs_all_steps(admin: UserAdmin, client: MagicMock) -> None:
    out = admin.reset_mfa(ADMIN, {"username": "bob"})
    common = {"UserPoolId": "pool-1", "Username": "bob"}
    client.admin_delete_software_token.assert_called_once_with(**common)
    pw = out["temporaryPassword"]
    client.admin_set_user_password.assert_called_once_with(**common, Password=pw, Permanent=False)
    client.admin_user_global_sign_out.assert_called_once_with(**common)
    assert len(pw) >= 12
    assert any(c.isupper() for c in pw)
    assert any(c.islower() for c in pw)
    assert any(c.isdigit() for c in pw)
    assert any(not c.isalnum() for c in pw)


def test_reset_mfa_passwords_are_random(admin: UserAdmin) -> None:
    a = admin.reset_mfa(ADMIN, {"username": "bob"})["temporaryPassword"]
    b = admin.reset_mfa(ADMIN, {"username": "bob"})["temporaryPassword"]
    assert a != b


def test_reset_mfa_falls_back_on_old_boto3(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_delete_software_token.side_effect = AttributeError
    admin.reset_mfa(ADMIN, {"username": "bob"})
    client.admin_set_user_mfa_preference.assert_called_once()
    client.admin_set_user_password.assert_called_once()


def test_cannot_reset_own_authenticator(admin: UserAdmin, client: MagicMock) -> None:
    with pytest.raises(ApiError) as err:
        admin.reset_mfa(ADMIN, {"username": "BOSS"})
    assert err.value.code == "SELF_RESET"
    client.admin_set_user_password.assert_not_called()


def test_reset_mfa_unknown_user_changes_nothing(admin: UserAdmin, client: MagicMock) -> None:
    client.admin_get_user.side_effect = ClientError("UserNotFoundException")
    with pytest.raises(ApiError) as err:
        admin.reset_mfa(ADMIN, {"username": "ghost"})
    assert err.value.status == 404
    client.admin_set_user_password.assert_not_called()


# --- routes ----------------------------------------------------------------------------


@pytest.fixture
def routed(client: MagicMock) -> Iterator[MagicMock]:
    with patch.object(handlers, "_user_admin", return_value=UserAdmin(client, "pool-1")):
        yield client


def _admin_token(make_token: TokenFactory) -> str:
    return make_token(sub="a1", username="boss", groups=["admins"])


def test_route_create_user(table: Any, make_token: TokenFactory, routed: MagicMock) -> None:
    body = json.dumps({"username": "bob", "email": "b@x.io"})
    status, out = call(make_event("POST", "/api/admin/users", _admin_token(make_token), body=body))
    assert status == 201
    assert out["username"] == "bob"


def test_route_accepts_base64_body(table: Any, make_token: TokenFactory, routed: MagicMock) -> None:
    event = make_event("POST", "/api/admin/users/resend-invite", _admin_token(make_token))
    event["body"] = base64.b64encode(b'{"username":"bob"}').decode()
    event["isBase64Encoded"] = True
    assert call(event)[0] == 200


def test_route_list_users(table: Any, make_token: TokenFactory, routed: MagicMock) -> None:
    status, out = call(make_event("GET", "/api/admin/users", _admin_token(make_token)))
    assert status == 200
    assert len(out["items"]) == 2


def test_route_reset_mfa(table: Any, make_token: TokenFactory, routed: MagicMock) -> None:
    body = json.dumps({"username": "bob"})
    path = "/api/admin/users/reset-mfa"
    status, out = call(make_event("POST", path, _admin_token(make_token), body=body))
    assert status == 200
    assert "temporaryPassword" in out


def test_route_forbidden_for_regular_user(
    table: Any, make_token: TokenFactory, routed: MagicMock
) -> None:
    body = json.dumps({"username": "bob", "email": "b@x.io"})
    status, out = call(make_event("POST", "/api/admin/users", make_token(), body=body))
    assert status == 403
    assert out["error"]["code"] == "FORBIDDEN"
    routed.admin_create_user.assert_not_called()


@pytest.mark.parametrize("body", ["{not json", "[1,2]", "x" * 5000])
def test_route_rejects_bad_bodies(
    table: Any, make_token: TokenFactory, routed: MagicMock, body: str
) -> None:
    status, _ = call(make_event("POST", "/api/admin/users", _admin_token(make_token), body=body))
    assert status in (400, 413)


def test_route_rejects_bad_base64(table: Any, make_token: TokenFactory, routed: MagicMock) -> None:
    event = make_event("POST", "/api/admin/users", _admin_token(make_token), body="%%%")
    event["isBase64Encoded"] = True
    assert call(event)[0] == 400


def test_route_empty_body_is_validation_error(
    table: Any, make_token: TokenFactory, routed: MagicMock
) -> None:
    status, out = call(make_event("POST", "/api/admin/users", _admin_token(make_token)))
    assert (status, out["error"]["code"]) == (400, "INVALID_USERNAME")


def test_wrong_method_on_users_path_is_405(table: Any, make_token: TokenFactory) -> None:
    assert call(make_event("DELETE", "/api/admin/users", _admin_token(make_token)))[0] == 405


def test_user_admin_factory_builds_client(env: None) -> None:
    assert isinstance(handlers._user_admin(), UserAdmin)
