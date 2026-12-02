"""Admin user management (invite employees, reset a lost authenticator) on the Cognito pool.

This replaces running scripts/create-user.sh and scripts/reset-mfa.sh by hand. Every call is
admin-only, and the caller must be a different person from the target for destructive actions.
"""

from __future__ import annotations

import re
import secrets
import string
from typing import Any

from .responses import ApiError
from .service import ADMIN_GROUP, User

USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,63}$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,63}$")
MAX_USERS = 500


def _require_admin(user: User) -> None:
    if not user.is_admin:
        raise ApiError(403, "FORBIDDEN", "Admins only")


def _username(body: dict[str, Any]) -> str:
    value = body.get("username")
    if not isinstance(value, str) or not USERNAME_RE.match(value):
        msg = (
            "User ID must be 2-64 characters: letters, numbers, dot, dash or underscore, "
            "starting with a letter or number."
        )
        raise ApiError(400, "INVALID_USERNAME", msg)
    return value


def _email(body: dict[str, Any]) -> str:
    value = body.get("email")
    if not isinstance(value, str) or not EMAIL_RE.match(value.strip()):
        raise ApiError(400, "INVALID_EMAIL", "Enter a valid email address.")
    return value.strip()


def _attr(user: dict[str, Any], name: str) -> str | None:
    for item in user.get("Attributes", []):
        if item.get("Name") == name:
            return item.get("Value")
    return None


def _public(user: dict[str, Any], admins: set[str]) -> dict[str, Any]:
    name = user["Username"]
    created = user.get("UserCreateDate")
    return {
        "username": name,
        "email": _attr(user, "email"),
        "status": user.get("UserStatus"),
        "enabled": bool(user.get("Enabled", True)),
        "isAdmin": name in admins,
        "createdAt": created.isoformat() if hasattr(created, "isoformat") else None,
    }


def _temp_password() -> str:
    """One-time password that satisfies the pool policy (12+, upper, lower, digit, symbol)."""
    alphabet = string.ascii_letters + string.digits
    body = "".join(secrets.choice(alphabet) for _ in range(14))
    return f"Tmp-{body}#9"


class UserAdmin:
    def __init__(self, client: Any, pool_id: str) -> None:
        self._c = client
        self._pool = pool_id

    # -- helpers ---------------------------------------------------------------------
    def _error_code(self, err: Exception) -> str:
        response = getattr(err, "response", None) or {}
        return str((response.get("Error") or {}).get("Code", ""))

    def _admins(self) -> set[str]:
        names: set[str] = set()
        token: str | None = None
        while True:
            kwargs: dict[str, Any] = {
                "UserPoolId": self._pool,
                "GroupName": ADMIN_GROUP,
                "Limit": 60,
            }
            if token:
                kwargs["NextToken"] = token
            page = self._c.list_users_in_group(**kwargs)
            names.update(u["Username"] for u in page.get("Users", []))
            token = page.get("NextToken")
            if not token:
                return names

    def _ensure_exists(self, username: str) -> dict[str, Any]:
        try:
            return self._c.admin_get_user(UserPoolId=self._pool, Username=username)
        except Exception as err:
            if self._error_code(err) == "UserNotFoundException":
                raise ApiError(404, "USER_NOT_FOUND", f"No user named '{username}'.") from None
            raise

    # -- operations ------------------------------------------------------------------
    def list_users(self, caller: User) -> dict[str, Any]:
        _require_admin(caller)
        admins = self._admins()
        users: list[dict[str, Any]] = []
        token: str | None = None
        while len(users) < MAX_USERS:
            kwargs: dict[str, Any] = {"UserPoolId": self._pool, "Limit": 60}
            if token:
                kwargs["PaginationToken"] = token
            page = self._c.list_users(**kwargs)
            users.extend(_public(u, admins) for u in page.get("Users", []))
            token = page.get("PaginationToken")
            if not token:
                break
        users.sort(key=lambda u: u["username"].lower())
        return {"items": users}

    def create_user(self, caller: User, body: dict[str, Any]) -> dict[str, Any]:
        _require_admin(caller)
        username, email = _username(body), _email(body)
        make_admin = body.get("isAdmin") is True
        try:
            created = self._c.admin_create_user(
                UserPoolId=self._pool,
                Username=username,
                UserAttributes=[
                    {"Name": "email", "Value": email},
                    {"Name": "email_verified", "Value": "true"},
                ],
                DesiredDeliveryMediums=["EMAIL"],
            )
        except Exception as err:
            code = self._error_code(err)
            if code == "UsernameExistsException":
                raise ApiError(409, "USER_EXISTS", f"User '{username}' already exists.") from None
            if code in {"InvalidParameterException", "InvalidPasswordException"}:
                raise ApiError(400, "INVALID_USER", "Cognito rejected these details.") from None
            raise
        if make_admin:
            self._c.admin_add_user_to_group(
                UserPoolId=self._pool, Username=username, GroupName=ADMIN_GROUP
            )
        return _public(created["User"], {username} if make_admin else set())

    def resend_invite(self, caller: User, body: dict[str, Any]) -> dict[str, Any]:
        _require_admin(caller)
        username = _username(body)
        found = self._ensure_exists(username)
        if found.get("UserStatus") != "FORCE_CHANGE_PASSWORD":
            msg = "This user already finished setting up. Use 'Reset authenticator' instead."
            raise ApiError(409, "ALREADY_ACTIVE", msg)
        self._c.admin_create_user(
            UserPoolId=self._pool,
            Username=username,
            MessageAction="RESEND",
            DesiredDeliveryMediums=["EMAIL"],
        )
        return {"username": username, "resent": True}

    def reset_mfa(self, caller: User, body: dict[str, Any]) -> dict[str, Any]:
        """Lost phone: remove the authenticator, invalidate the password, end all sessions."""
        _require_admin(caller)
        username = _username(body)
        if username.lower() == caller.username.lower():
            raise ApiError(400, "SELF_RESET", "You cannot reset your own authenticator here.")
        self._ensure_exists(username)
        common = {"UserPoolId": self._pool, "Username": username}
        try:
            self._c.admin_delete_software_token(**common)
        except AttributeError:  # older boto3 in the Lambda runtime
            self._c.admin_set_user_mfa_preference(
                **common, SoftwareTokenMfaSettings={"Enabled": False, "PreferredMfa": False}
            )
        temp = _temp_password()
        self._c.admin_set_user_password(**common, Password=temp, Permanent=False)
        self._c.admin_user_global_sign_out(**common)
        return {"username": username, "temporaryPassword": temp}
