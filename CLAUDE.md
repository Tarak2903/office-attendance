# CLAUDE.md — Office Attendance App (Angular + Python Lambda on AWS)

This file is Claude Code's standing brief for this repository. Read it fully before doing
anything. The phased slash commands in `.claude/commands/` drive the build; `/build-all`
runs every phase in order.

---

## 1. What we are building

An office attendance web app, split across **two GitHub repos** (decided 2026-12-02):
`office-attendance-backend` (this one: backend, infra, bootstrap, admin scripts) and
`office-attendance-frontend` (Angular site only; it deploys to the S3 bucket owned by the backend stack
using its own least-privilege OIDC role). A feature touching both is two PRs, backend merged first.

1. **Login with mandatory MFA**
   - Factor 1: username (user_id) + password.
   - Factor 2: **Authenticator app (TOTP, RFC 6238)** — works with Google Authenticator,
     Microsoft Authenticator, Authy, 2FAS, etc. No vendor SDK is needed: Cognito generates the
     secret, the app shows a QR code, the user's authenticator app produces 6-digit codes.
   - Email OTP and SMS are deliberately NOT used (they are not free). Do not add them.
   - Users can re-enrol a new phone from Settings; an admin can reset a user's authenticator
     if they lose their phone (admin **Users** page in the app; `scripts/reset-mfa.sh` is the fallback).
   - No self sign-up. An admin creates users from the app's **Users** page (fallback: `scripts/create-user.sh`, needed for the first admin). New users get a temporary
     password by email and must set a new one on first login.
2. **Attendance**: after login, a user can **Sign In** (start of day) and **Sign Out**
   (end of day) — one of each per calendar day, timestamped by the server, never the browser.
   Users see today's status and their history. Users in the `admins` group see a
   per-day report for everyone.
3. **Hosting**: Angular frontend on S3, Python backend on AWS Lambda, deployed with
   GitHub Actions (OIDC, no stored keys).

---

## 2. Architecture (do not change without asking the user)

| Concern | Service | Notes |
|---|---|---|
| Auth + MFA | **Amazon Cognito User Pool**, `UserPoolTier: ESSENTIALS` (10,000 MAU/month free, no expiry) | `MfaConfiguration: ON`, `EnabledMfas: [SOFTWARE_TOKEN_MFA]` only. No SMS, no email MFA. |
| Emails (invites, password reset) | **Cognito default email** (`EmailSendingAccount: COGNITO_DEFAULT`) | Free; limited to ~50 emails/day, plenty for invites/resets. No SES. |
| API | **Lambda Function URL** (HTTPS), routes under `/api/*` (NOT API Gateway — it is not in AWS's always-free list) | Called directly by the browser; Function URL CORS allows only the S3 website origin. Lambda verifies the Cognito JWT itself (PyJWT + JWKS, cached). Abuse cap: the account's Lambda concurrency limit (10 on new accounts); `ReservedConcurrency` parameter (default 0) once the quota is raised. |
| Backend | **AWS Lambda, Python 3.13, arm64**, boto3 + `PyJWT[crypto]` only | Deployed with **AWS SAM**. Packaged by `scripts/package-backend.sh` (pip downloads arm64/py3.13 wheels; no Docker), then `sam deploy`. |
| Data | **DynamoDB, PROVISIONED mode, 5 RCU / 5 WCU** (table + GSI combined ≤ 25 each) | Always-free covers provisioned capacity, not on-demand. Table `Attendance`: PK `userId` (Cognito `sub`), SK `workDate` (YYYY-MM-DD in office TZ). GSI `byDate`: PK `workDate`, SK `userId`. No PITR (it is billed). |
| Frontend | **Angular** (latest stable, standalone components, signals) + **aws-amplify v6 (Auth only)** | Built in CI, uploaded to the S3 website bucket. |
| Frontend delivery | **S3 static website hosting** (public-read objects, HTTP only) | Owner's decision, see §2.1. CSP is injected as a `<meta>` tag at deploy. |
| CI | **GitHub Actions** (`ci.yml`) | Lint + tests on every PR; required by branch protection on `main`. |
| CD | **GitHub Actions** (`deploy.yml`) on push to `main` | Assumes the deploy role via **OIDC** (no stored AWS keys), runs `scripts/deploy-backend.sh` (package + `sam deploy`). The frontend repo has its own `deploy.yml` → `scripts/deploy.sh` (`ng build`, CSP, `s3 sync`) using the separate `FrontendDeployRole`. CodeBuild was dropped on 2026-12-01 (owner's choice): the account's CodeBuild quota was 0, and Actions minutes are free for public repos. |
| One-time bootstrap | `infra/bootstrap.yaml` (CloudFormation) | GitHub OIDC provider, GitHub deploy role (trusts GitHub's immutable `repo:OWNER@ID/REPO@ID:ref:refs/heads/main` subject), budget alarm. Deployed once with `scripts/deploy-bootstrap.sh`. |

### 2.1 Hosting decision: S3 website over HTTP (no CloudFront)
The original design served the site through CloudFront for HTTPS. On 2026-12-01 AWS refused to
create CloudFront resources until the account is verified by AWS Support, and the owner chose —
after being told the risks — to use **S3 static website hosting over HTTP** and drop CloudFront.
Known trade-offs: the page itself is not encrypted (it could be tampered with on untrusted
networks), browsers show "Not secure", the bucket is public-read, and there are no HSTS/security
response headers. Passwords/codes still go to Cognito over HTTPS and API calls go to the HTTPS
Function URL. Do not reintroduce CloudFront unless the owner asks (it needs the account verified).

### 2.2 Free-tier guardrails (hard rules)
Every resource must sit inside an AWS **always-free** allowance:
- Cognito Essentials (10,000 MAU/month free), Lambda (1M requests/month), DynamoDB provisioned
  ≤ 25 RCU/WCU and ≤ 25 GB, S3 (site is a few MB). Builds run on GitHub Actions (free for public repos).
- Not allowed: API Gateway, NAT gateways, VPCs, WAF add-ons, PITR, provisioned concurrency,
  SMS, X-Ray, custom domains with paid certificates/Route 53 hosted zones, DynamoDB on-demand.
- No SES and no third-party email service: the user chose authenticator-app-only MFA to stay at $0.
- Keep deploys fast (npm cache, docs-only changes skip deploy). If the repo becomes private, watch
  the 2,000 free Actions minutes/month.
- Log retention 7 days. Frontend build artifacts only; keep the bucket tiny.

### 2.3 Region and time zone
- Default region: value of `AWS_REGION` in `project.env` (suggested `ap-south-1`).
- `OFFICE_TZ` (default `Asia/Kolkata`) decides which calendar day a sign-in belongs to.
  Use `zoneinfo`, never naive datetimes. Store timestamps as ISO-8601 UTC.

---

## 3. Repository layout (target)

```
.
├── CLAUDE.md
├── project.env              # non-secret config filled in by the user (gitignored copy of project.env.example)
├── .github/workflows/
│   ├── ci.yml               # PR checks
│   └── deploy.yml           # main → OIDC → deploy scripts
├── infra/
│   ├── bootstrap.yaml       # one-time CI/CD + budget stack
│   ├── template.yaml        # SAM app stack (Cognito, Lambda + Function URL, DynamoDB, S3 website)
│   └── samconfig.toml
├── backend/
│   ├── src/attendance/      # handlers, service, repository, time utils, http responses
│   ├── tests/               # pytest + moto
│   └── requirements-dev.txt
│                            # (frontend/ moved to the separate office-attendance-frontend repo)
└── scripts/
    ├── preflight.sh
    ├── create-user.sh       # admin creates an employee
    ├── reset-mfa.sh         # admin resets a lost authenticator
    └── e2e_smoke.py         # full login+MFA+attendance smoke test with a throwaway user
```

---

## 4. Backend contract

All routes live under `/api` on the Lambda Function URL and require a valid Cognito **access
token** (`Authorization: Bearer …`). The Lambda validates signature (JWKS from the pool's
issuer URL, cached per container), `iss`, `exp`, `token_use == "access"` and `client_id`.
The user identity comes **only** from the verified claims (`sub`, `username`, `cognito:groups`) —
never from the request body or query string. A tiny router in `handlers.py` dispatches by
method + path (Function URL event format = API Gateway payload v2).

| Method | Path | Behaviour |
|---|---|---|
| GET | `/attendance/today` | Today's record for caller or `{status:"NOT_SIGNED_IN"}` |
| POST | `/attendance/sign-in` | Conditional put (`attribute_not_exists(userId)`). 201 on success, **409** if already signed in today. |
| POST | `/attendance/sign-out` | Conditional update (`attribute_exists(signInAt) AND attribute_not_exists(signOutAt)`). Sets `signOutAt`, `workedMinutes`. 200, **409** if not signed in or already signed out. |
| GET | `/attendance/history?from=YYYY-MM-DD&to=YYYY-MM-DD` | Caller's records, max 62-day range, validated. |
| GET | `/admin/attendance?date=YYYY-MM-DD` | 403 unless `admins` in `cognito:groups`. Queries GSI `byDate`. |
| GET | `/admin/users` | Admin only. Lists pool users (+ `isAdmin`, status). |
| POST | `/admin/users` | Admin only. `{username,email,isAdmin?}` → `AdminCreateUser` (invite email). 409 if the user exists. |
| POST | `/admin/users/resend-invite` | Admin only. `{username}`; only while the user is still `FORCE_CHANGE_PASSWORD`. |
| POST | `/admin/users/reset-mfa` | Admin only. `{username}`; removes the authenticator, sets a one-time password (returned once), global sign-out. Cannot target yourself. |

Item shape: `userId, workDate, username, signInAt, signOutAt?, workedMinutes?, tz, createdAt`.
Errors are JSON `{ "error": { "code": "...", "message": "..." } }`. No stack traces to clients.
Lambda IAM: only `GetItem/PutItem/UpdateItem/Query` on the table (and its GSI for the admin function), plus the
nine `cognito-idp` admin actions in `template.yaml` (`ManageUsersInPool`) scoped to this user pool; the same list is
allowed by the permissions boundary in `bootstrap.yaml`.

---

## 5. Frontend contract

Routes: `/login`, `/mfa` (setup + challenge), `/new-password`, `/dashboard`, `/history`,
`/settings`, `/admin` (admins only), `/admin/users` (admins only: invite, resend invite, reset
authenticator). Functional route guards for auth and admin. This section describes the app in the
**frontend repo** (`office-attendance-frontend`).

The login flow is a small state machine over Amplify v6 `signIn` / `confirmSignIn`
`nextStep.signInStep` values. Handle at least:
`CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED`, `CONTINUE_SIGN_IN_WITH_MFA_SETUP_SELECTION`,
`CONTINUE_SIGN_IN_WITH_TOTP_SETUP` (show QR from `totpSetupDetails.getSetupUri(appName)`
rendered with the `qrcode` package, plus the secret as text), `CONFIRM_SIGN_IN_WITH_TOTP_CODE`,
`DONE`. (With only TOTP enabled, Cognito may still return
`CONTINUE_SIGN_IN_WITH_MFA_SETUP_SELECTION` — if so, auto-select TOTP without showing a choice.) **Check the current Amplify docs** for exact step
names before coding; if they differ, follow the docs and update this file.

Runtime config: the app loads `/config.json` at startup (`region`, `userPoolId`,
`userPoolClientId`, `apiUrl` (the HTTPS Function URL + `/api`), `appName`, `officeTz`). It is generated at deploy time from
stack outputs — never hard-code IDs in source.

UI: clean, responsive, accessible (labels, focus states, keyboard). Dashboard shows a live
clock, today's status, one primary button (Sign In → Sign Out → "Done for today").

---

## 6. Rules Claude must follow

1. **Secrets**: Never ask the user to paste AWS keys, passwords or tokens into the chat.
   AWS access comes from the user's own `aws configure` / `aws sso login` profile; GitHub
   from `gh auth login`. Never write credentials to files, logs, or commits. Never read `~/.aws`.
2. **Config** lives in `project.env` (non-secret). Source it in scripts; if a value is missing,
   stop and tell the user exactly which line to fill.
3. **Verify before acting**: run `aws sts get-caller-identity` and confirm the account ID and
   region with the user once, at the start of preflight.
4. **Docs drift**: AWS, Angular, Amplify and GitHub Actions change. When unsure about a
   property name, runtime version or action version, check the official
   docs (WebFetch) rather than guessing. Pin GitHub Actions to a major version.
5. **Cost**: Only use services in §2 and obey §2.2. Keep the budget alarm. Before adding any
   resource not already listed, check it is always-free and ask the user.
6. **Destructive actions** (deleting stacks, buckets, users, tables, IAM roles; force-push;
   rewriting git history) require the user's explicit confirmation in chat.
7. **Quality gates** before every commit: `ruff check`, `pytest` (backend, ≥ 85% coverage on
   `service` and `repository`), `ng lint`, `ng test --no-watch` (Vitest), `ng build`, `sam validate --lint`.
8. **Small commits** with clear messages, on a feature branch per phase, merged to `main`
   via PR (`gh pr create` / `gh pr merge --squash`) once CI is green.
9. After each phase, append a short entry to `docs/PROGRESS.md` (what was done, stack
   outputs, anything the user must do) and tell the user in 2–4 lines.
10. If something fails twice the same way, stop, explain the error plainly, and propose a fix
    instead of looping.

---

## 7. Things only the human can do (Claude should prompt for these, at the right moment)

- Create the AWS account, set up billing, and log in locally (`aws configure` or `aws sso login`).
- `gh auth login` once.
- Upgrade the AWS account from the Free plan to the Paid plan before the 6-month Free-plan end
  date (always-free allowances continue; the app keeps costing $0 within them).
- Scan the QR code with an authenticator app during the first real login.
- Approve tool permissions Claude Code asks for.
