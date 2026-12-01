"""End-to-end smoke test against the deployed stack.

Creates a throwaway Cognito user, signs in with SRP + authenticator (TOTP) exactly like the web
app, exercises every API rule, checks the website, and always deletes the user and its data.

Run:  python3 -I scripts/e2e_smoke.py        (deps: scripts/requirements-e2e.txt)
Uses your local AWS profile from project.env; never prints tokens or passwords.
"""

from __future__ import annotations

import os
import secrets
import string
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import boto3
import pyotp
import requests
from pycognito.aws_srp import AWSSRP

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 15
results: list[tuple[bool, str]] = []


def load_env() -> dict[str, str]:
    env: dict[str, str] = {}
    path = ROOT / "project.env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    for k in ("PROJECT_NAME", "AWS_REGION", "AWS_PROFILE", "OFFICE_TZ"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def check(ok: bool, label: str) -> bool:
    results.append((ok, label))
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")
    return ok


def strong_password() -> str:
    alphabet = string.ascii_letters + string.digits
    core = "".join(secrets.choice(alphabet) for _ in range(20))
    return f"Aa1!{core}"


def outputs(cfn: Any, stack: str) -> dict[str, str]:
    stack_desc = cfn.describe_stacks(StackName=stack)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack_desc.get("Outputs", [])}


def srp_login(idp: Any, pool: str, client_id: str, user: str, password: str) -> dict[str, Any]:
    srp = AWSSRP(username=user, password=password, pool_id=pool, client_id=client_id, client=idp)
    params = srp.get_auth_params()
    resp = idp.initiate_auth(AuthFlow="USER_SRP_AUTH", AuthParameters=params, ClientId=client_id)
    assert resp["ChallengeName"] == "PASSWORD_VERIFIER", resp.get("ChallengeName")
    answer = srp.process_challenge(resp["ChallengeParameters"], params)
    return idp.respond_to_auth_challenge(
        ClientId=client_id, ChallengeName="PASSWORD_VERIFIER", ChallengeResponses=answer
    )


def fresh_code(totp: pyotp.TOTP, last: str | None) -> str:
    """Cognito rejects re-use of a code, so wait for the next 30 s window if needed."""
    code = totp.now()
    while code == last:
        time.sleep(2)
        code = totp.now()
    return code


def api_tests(api: str, site: str, token: str, today: str) -> None:
    auth = {"Authorization": f"Bearer {token}"}
    r = requests.get(f"{api}/attendance/today", timeout=TIMEOUT)
    check(r.status_code == 401, f"no token -> 401 (got {r.status_code})")
    r = requests.get(
        f"{api}/attendance/today", headers={"Authorization": "Bearer x.y.z"}, timeout=TIMEOUT
    )
    check(r.status_code == 401, f"forged token -> 401 (got {r.status_code})")

    r = requests.get(f"{api}/attendance/today", headers=auth, timeout=TIMEOUT)
    check(
        r.status_code == 200 and r.json().get("status") == "NOT_SIGNED_IN",
        "GET today -> NOT_SIGNED_IN",
    )
    r = requests.post(
        f"{api}/attendance/sign-in", headers=auth, json={"userId": "someone-else"}, timeout=TIMEOUT
    )
    body = r.json()
    check(
        r.status_code == 201 and body.get("status") == "SIGNED_IN",
        f"sign-in -> 201 (got {r.status_code})",
    )
    check(body.get("userId") != "someone-else", "identity comes from the token, not the body")
    r = requests.post(f"{api}/attendance/sign-in", headers=auth, timeout=TIMEOUT)
    check(r.status_code == 409, f"second sign-in -> 409 (got {r.status_code})")
    r = requests.post(f"{api}/attendance/sign-out", headers=auth, timeout=TIMEOUT)
    check(
        r.status_code == 200 and r.json().get("status") == "SIGNED_OUT",
        f"sign-out -> 200 (got {r.status_code})",
    )
    r = requests.post(f"{api}/attendance/sign-out", headers=auth, timeout=TIMEOUT)
    check(r.status_code == 409, f"second sign-out -> 409 (got {r.status_code})")
    r = requests.get(
        f"{api}/attendance/history",
        headers=auth,
        params={"from": today, "to": today},
        timeout=TIMEOUT,
    )
    days = [i["workDate"] for i in r.json().get("items", [])] if r.ok else []
    check(r.status_code == 200 and today in days, "history contains today")
    r = requests.get(
        f"{api}/attendance/history",
        headers=auth,
        params={"from": "2020-01-01", "to": today},
        timeout=TIMEOUT,
    )
    check(r.status_code == 400, f"history range > 62 days -> 400 (got {r.status_code})")
    r = requests.get(f"{api}/admin/attendance", headers=auth, timeout=TIMEOUT)
    check(r.status_code == 403, f"admin report as non-admin -> 403 (got {r.status_code})")

    pre = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization",
    }
    r = requests.options(
        f"{api}/attendance/sign-in", headers={**pre, "Origin": site}, timeout=TIMEOUT
    )
    check(r.headers.get("Access-Control-Allow-Origin") == site, "CORS allows the site origin")
    r = requests.options(
        f"{api}/attendance/sign-in",
        headers={**pre, "Origin": "http://evil.example"},
        timeout=TIMEOUT,
    )
    check("Access-Control-Allow-Origin" not in r.headers, "CORS rejects other origins")


def mfa_reset_tests(
    idp: Any, pool: str, client_id: str, username: str, old_password: str, token: str
) -> None:
    temp_password = strong_password()
    idp.admin_delete_software_token(UserPoolId=pool, Username=username)
    idp.admin_set_user_password(
        UserPoolId=pool, Username=username, Password=temp_password, Permanent=False
    )
    idp.admin_user_global_sign_out(UserPoolId=pool, Username=username)

    try:
        srp_login(idp, pool, client_id, username, old_password)
        check(False, "old password rejected after reset")
    except idp.exceptions.NotAuthorizedException:
        check(True, "old password rejected after reset")

    try:
        idp.get_user(AccessToken=token)
        check(False, "old session revoked by global sign-out")
    except idp.exceptions.NotAuthorizedException:
        check(True, "old session revoked by global sign-out")

    resp = srp_login(idp, pool, client_id, username, temp_password)
    check(
        resp.get("ChallengeName") == "NEW_PASSWORD_REQUIRED",
        f"one-time password forces a new password ({resp.get('ChallengeName')})",
    )
    resp = idp.respond_to_auth_challenge(
        ClientId=client_id,
        ChallengeName="NEW_PASSWORD_REQUIRED",
        Session=resp["Session"],
        ChallengeResponses={"USERNAME": username, "NEW_PASSWORD": strong_password()},
    )
    check(
        resp.get("ChallengeName") == "MFA_SETUP",
        f"a new authenticator must be enrolled ({resp.get('ChallengeName')})",
    )


def site_tests(site: str, bucket: str, region: str) -> None:
    r = requests.get(site + "/", timeout=TIMEOUT)
    check(r.status_code == 200 and "<app-root" in r.text, "site / returns the app (HTML)")
    check('http-equiv="Content-Security-Policy"' in r.text, "index.html carries a CSP meta tag")
    r = requests.get(site + "/config.json", timeout=TIMEOUT)
    try:
        cfg = r.json()
        ok = all(cfg.get(k) for k in ("userPoolId", "userPoolClientId", "apiUrl", "officeTz"))
    except ValueError:
        ok = False
    check(r.status_code == 200 and ok, "config.json is valid and complete")
    r = requests.get(site + "/some/deep/link", timeout=TIMEOUT)
    check(
        "<app-root" in r.text,
        f"deep link serves index.html (status {r.status_code}, expected for S3 websites)",
    )
    r = requests.get(f"https://{bucket}.s3.{region}.amazonaws.com/", timeout=TIMEOUT)
    check(r.status_code == 403, f"bucket listing is denied (got {r.status_code})")


def main() -> int:
    env = load_env()
    project, region = env.get("PROJECT_NAME"), env.get("AWS_REGION")
    if not project or not region:
        print("Set PROJECT_NAME and AWS_REGION in project.env")
        return 2
    tz = env.get("OFFICE_TZ", "Asia/Kolkata")
    session = boto3.Session(profile_name=env.get("AWS_PROFILE") or None, region_name=region)
    idp = session.client("cognito-idp")
    table_api = session.client("dynamodb")
    out = outputs(session.client("cloudformation"), f"{project}-app")
    pool, client_id = out["UserPoolId"], out["UserPoolClientId"]
    api, site = out["ApiUrl"].rstrip("/"), out["FrontendUrl"].rstrip("/")
    today = datetime.now(ZoneInfo(tz)).date().isoformat()

    username = f"e2e-{int(time.time())}"
    password = strong_password()
    sub = None
    print(f"Throwaway user: {username}")
    try:
        idp.admin_create_user(
            UserPoolId=pool,
            Username=username,
            MessageAction="SUPPRESS",
            UserAttributes=[
                {"Name": "email", "Value": f"{username}@example.invalid"},
                {"Name": "email_verified", "Value": "true"},
            ],
        )
        idp.admin_set_user_password(
            UserPoolId=pool, Username=username, Password=password, Permanent=True
        )
        attrs = idp.admin_get_user(UserPoolId=pool, Username=username)["UserAttributes"]
        sub = next(a["Value"] for a in attrs if a["Name"] == "sub")

        print("1) First login: password -> authenticator setup")
        resp = srp_login(idp, pool, client_id, username, password)
        check(
            resp.get("ChallengeName") == "MFA_SETUP",
            f"password accepted, MFA setup required ({resp.get('ChallengeName')})",
        )
        assoc = idp.associate_software_token(Session=resp["Session"])
        totp = pyotp.TOTP(assoc["SecretCode"])
        code = totp.now()
        ver = idp.verify_software_token(
            Session=assoc["Session"], UserCode=code, FriendlyDeviceName="e2e"
        )
        check(ver.get("Status") == "SUCCESS", "authenticator code verified")
        done = idp.respond_to_auth_challenge(
            ClientId=client_id,
            ChallengeName="MFA_SETUP",
            ChallengeResponses={"USERNAME": username},
            Session=ver["Session"],
        )
        check("AuthenticationResult" in done, "tokens issued after MFA setup")

        print("2) Later login: password -> 6-digit code (may wait up to 30 s for a fresh code)")
        resp = srp_login(idp, pool, client_id, username, password)
        check(
            resp.get("ChallengeName") == "SOFTWARE_TOKEN_MFA",
            f"authenticator code requested ({resp.get('ChallengeName')})",
        )
        done = idp.respond_to_auth_challenge(
            ClientId=client_id,
            ChallengeName="SOFTWARE_TOKEN_MFA",
            Session=resp["Session"],
            ChallengeResponses={
                "USERNAME": resp["ChallengeParameters"].get("USER_ID_FOR_SRP", username),
                "SOFTWARE_TOKEN_MFA_CODE": fresh_code(totp, code),
            },
        )
        token = done["AuthenticationResult"]["AccessToken"]
        check(bool(token), "signed in with password + authenticator code")

        print("3) API rules")
        api_tests(api, site, token, today)

        print("3b) Lost-phone reset (same calls as scripts/reset-mfa.sh)")
        mfa_reset_tests(idp, pool, client_id, username, password, token)
    except Exception as exc:  # report and fall through to cleanup
        check(False, f"unexpected error: {type(exc).__name__}: {exc}")
    finally:
        print("4) Cleanup")
        try:
            idp.admin_delete_user(UserPoolId=pool, Username=username)
            check(True, "throwaway user deleted")
        except idp.exceptions.UserNotFoundException:
            pass
        if sub:
            table_api.delete_item(
                TableName=out["TableName"],
                Key={"userId": {"S": sub}, "workDate": {"S": today}},
            )
            check(True, "throwaway attendance record deleted")

    print("5) Website")
    site_tests(site, out["FrontendBucket"], region)

    failed = [label for ok, label in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
