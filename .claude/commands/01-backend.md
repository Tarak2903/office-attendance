---
description: Phase 1 — Python Lambda backend + SAM template (Cognito with authenticator-app MFA, Function URL, DynamoDB, S3+CloudFront)
---

Run Phase 1. Work on branch `phase-1-backend`. Follow CLAUDE.md §2, §4, §6.

## 1. Backend code — `backend/src/attendance/`
- `timeutil.py`: `now_utc()`, `work_date(now, tz)` using `zoneinfo`; injectable clock for tests.
- `responses.py`: JSON helpers, error envelope, consistent headers.
- `repository.py`: DynamoDB access (boto3 resource created once per container). Conditional
  writes exactly as in CLAUDE.md §4. Translate `ConditionalCheckFailedException` → domain errors.
- `service.py`: business rules (sign in, sign out, worked minutes, history range validation ≤ 62 days).
- `auth.py`: check `X-Origin-Verify` header equals the secret (constant-time compare), then verify
  the Bearer access token with PyJWT (`PyJWKClient` cached at module level; check `iss`, `exp`,
  `token_use`, `client_id`). Return claims or raise 401.
- `handlers.py`: single Lambda entry point + small router by method/path under `/api`;
  identity only from verified claims; admin routes check `cognito:groups`.
  Structured JSON logging (no tokens, no PII beyond username).
- Runtime deps: `PyJWT[crypto]` only (in `backend/src/requirements.txt`).

## 2. Tests — `backend/tests/`
pytest + moto (`mock_aws`). Auth tests use a locally generated RSA key + fake JWKS: missing/invalid
origin header → 403, expired/wrong-client/id-token → 401, valid → 200. Also cover: first sign-in, double sign-in → 409, sign-out without sign-in → 409,
double sign-out → 409, worked minutes, day boundary at midnight in OFFICE_TZ (e.g. 23:59 vs 00:01 IST),
history range validation, admin 403 vs 200, identity taken from claims not body.
`backend/requirements-dev.txt`: pytest, pytest-cov, moto[dynamodb], boto3, ruff.
Gate: `ruff check backend && pytest backend --cov=attendance --cov-fail-under=85`.

## 3. SAM template — `infra/template.yaml`
Parameters: `ProjectName`, `OfficeTz`, `OriginVerifySecret` (NoEcho).
Resources (check each CloudFormation property name against current AWS docs):
- **UserPool**: `UserPoolTier: ESSENTIALS`; `MfaConfiguration: "ON"`;
  `EnabledMfas: [SOFTWARE_TOKEN_MFA]` (nothing else); `EmailConfiguration.EmailSendingAccount:
  COGNITO_DEFAULT`; `AdminCreateUserConfig.AllowAdminCreateUserOnly: true` with a friendly invite
  template that includes the site URL; `UsernameConfiguration.CaseSensitive: false`; required `email`;
  `AccountRecoverySetting` → verified_email; strong `PasswordPolicy` (12+ chars, password history);
  `DeletionProtection: ACTIVE`. No SMS config.
- **UserPoolClient**: no secret; `ExplicitAuthFlows: [ALLOW_USER_SRP_AUTH, ALLOW_REFRESH_TOKEN_AUTH]`;
  `PreventUserExistenceErrors: ENABLED`; access/id token 60 min, refresh 12 h; `EnableTokenRevocation`.
- **UserPoolGroup** `admins`.
- **DynamoDB table** per CLAUDE.md §2: `BillingMode: PROVISIONED`, table 5/5, GSI `byDate` 5/5,
  SSE (AWS-owned key — free), `DeletionProtectionEnabled`. No PITR, no autoscaling.
- **NO API Gateway.** One **Function** (python3.13, arm64, 128 MB, 10 s, `CodeUri: ../backend/src`,
  `ReservedConcurrentExecutions: 10`) with `FunctionUrlConfig: { AuthType: NONE }`, least-privilege
  inline policy, env vars `TABLE_NAME`, `OFFICE_TZ`, `USER_POOL_ID`, `USER_POOL_CLIENT_ID`,
  `ORIGIN_VERIFY_SECRET`. Log group with 7-day retention.
- **Origin secret**: parameter `OriginVerifySecret` (NoEcho), generated once by Claude with
  `python3 -c "import secrets;print(secrets.token_urlsafe(32))"` and stored in samconfig parameter
  overrides locally + as a CodeBuild env var (from SSM Parameter Store **Standard** tier — free).
  Never commit it.
- **Frontend bucket**: all public access blocked, BucketOwnerEnforced, SSE-S3.
- **CloudFront** (two origins):
  - Default behaviour → S3 via OAC, `DefaultRootObject: index.html`, managed CachingOptimized.
  - Behaviour `/api/*` → the Function URL domain (custom origin, HTTPS only) with managed
    **CachingDisabled** + **AllViewerExceptHostHeader** origin request policy, all HTTP methods,
    and origin custom header `X-Origin-Verify: <secret>`.
  - SPA fallback: do NOT use distribution-wide custom error responses (they would swallow API
    404/403s). Use a small **CloudFront Function** (free tier) on the default behaviour's
    viewer-request that rewrites extension-less paths to `/index.html`.
  - HTTPS redirect, ResponseHeadersPolicy with HSTS, nosniff, frame DENY, referrer policy, and a
    CSP allowing `self` and `https://cognito-idp.${AWS::Region}.amazonaws.com`.
  - PriceClass_200 (includes India) or as the free plan requires. Bucket policy limited to this distribution's ARN.
  - If the account offers the **CloudFront flat-rate Free plan**, tell the user how to enrol the
    distribution (console step) — it caps CloudFront at $0.
- **Outputs**: `UserPoolId`, `UserPoolClientId`, `FrontendBucket`, `DistributionId`, `FrontendUrl`
  (API is `${FrontendUrl}/api`).

`infra/samconfig.toml`: stack name `${PROJECT_NAME}-app`, region, `capabilities = "CAPABILITY_IAM"`,
`resolve_s3 = true`, parameter overrides from project.env.

Gate: `sam validate --lint -t infra/template.yaml` and `sam build -t infra/template.yaml`.

## 4. First deploy (from the developer machine)
Ask the user before deploying. Then `sam deploy` with the profile from project.env. Watch stack
events; on failure, read the first `*_FAILED` event, fix, retry (max 2 times then stop and explain).
Print outputs into docs/PROGRESS.md.

## 5. First admin user
Write `scripts/create-user.sh <username> <email> [--admin]`: `admin-create-user` with the email
attribute (Cognito emails a temporary password for free), and add to `admins` if `--admin`.
Write `scripts/reset-mfa.sh <username>`: for a user who lost their phone — calls
`admin-delete-software-token` if available in the CLI (else `admin-set-user-mfa-preference` to
disable TOTP) and `admin-user-global-sign-out`, so the user re-enrols a new authenticator at next login.
Run it for `$ADMIN_USERNAME $ADMIN_EMAIL --admin` (ask first).

Commit, push branch, open PR. (CI arrives in Phase 3; merge after local gates pass.)
