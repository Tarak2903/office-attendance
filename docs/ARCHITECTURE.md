  # Office Attendance — Architecture

A small serverless web app. Employees sign in with a **user ID + password + 6-digit code from an
authenticator app**, then press **Sign In** at the start of the day and **Sign Out** at the end.
Admins see a daily report for everyone. Everything runs in one AWS account (`ap-south-1`, Mumbai)
inside AWS's always-free allowances, and deploys automatically from GitHub.

---

## 1. The big picture

```mermaid
flowchart LR
    subgraph Browser["Employee's browser"]
        SPA["Angular app<br/>(Amplify Auth)"]
    end

    subgraph AWS["AWS account 053578820578 · ap-south-1"]
        S3["S3 static website<br/>office-attendance-site-…<br/>(HTTP)"]
        COG["Cognito User Pool<br/>password + TOTP MFA"]
        URL["Lambda Function URL<br/>(HTTPS, CORS = site only)"]
        FN["Lambda: office-attendance-api<br/>Python 3.13 · arm64"]
        DDB[("DynamoDB<br/>office-attendance-Attendance<br/>+ GSI byDate")]
        CW["CloudWatch Logs<br/>7-day retention"]
    end

    Phone["Authenticator app<br/>(Google / Microsoft)"]

    SPA -- "1. load page, JS, config.json" --> S3
    SPA -- "2. SRP login + 6-digit code (HTTPS)" --> COG
    Phone -. "generates codes (offline)" .-> SPA
    SPA -- "3. API calls + Bearer access token (HTTPS)" --> URL
    URL --> FN
    FN -- "verify token signature (JWKS, cached)" --> COG
    FN -- "Get/Put/Update/Query" --> DDB
    FN --> CW
```

| Layer | Service | Why this choice |
|---|---|---|
| Website | **S3 static website hosting** | Free, simple. Serves the built Angular files. HTTP only (see §8). |
| Login + MFA | **Amazon Cognito** (Essentials tier) | Managed passwords and authenticator-app (TOTP) MFA; 10,000 users/month free. |
| API | **AWS Lambda + Function URL** | 1M requests/month free. No API Gateway (not always-free). |
| Data | **DynamoDB, provisioned 5/5** | Always-free covers provisioned capacity (not on-demand). |
| Logs | **CloudWatch Logs** | 7-day retention keeps it free. |
| CI/CD | **GitHub Actions + OIDC** | Free for public repos; no AWS keys stored in GitHub. |
| Guardrail | **AWS Budgets** | $5/month budget emails at 20 %, 80 %, 100 % (and 100 % forecast). |

---

## 2. Components in detail

### 2.1 Frontend — Angular app (`frontend/`)

- **Angular 22** (standalone components, signals, zoneless) + **aws-amplify v6** (Auth only) +
  `qrcode` for the setup QR code.
- **Runtime config:** at startup the app fetches `/config.json` (region, user pool ID, client ID,
  API URL, app name, office time zone). It is generated from the stack outputs at deploy time, so
  no IDs are hard-coded in source.
- **Pages**

  | Route | Who | What |
  |---|---|---|
  | `/login` | guests | User ID + password |
  | `/new-password` | mid-login | First login: choose a permanent password (rules shown live) |
  | `/mfa` | mid-login | First login: QR code + setup key, then 6-digit code. Later logins: code only |
  | `/dashboard` | signed in | Live clock (office time zone), today's status, one button: Sign in → Sign out → Done for today |
  | `/history` | signed in | Own records for a date range (≤ 62 days) with total hours |
  | `/settings` | signed in | Move authenticator to a new phone; change password |
  | `/admin` | `admins` group | Everyone's attendance for a day, counts, CSV download |

- **Guards:** `authGuard`, `adminGuard`, `guestGuard`, and a step guard so `/mfa` and
  `/new-password` only open mid-login.
- **HTTP interceptor:** adds `Authorization: Bearer <access token>` **only** to requests whose URL
  starts with the configured API URL; on `401` it signs out and returns to `/login`.
- **Security in the browser:** Content-Security-Policy as a `<meta>` tag (injected at deploy:
  scripts only from the site, network only to the site, Cognito and the API), refuses to run inside
  a frame (anti-clickjacking), no `innerHTML`, CSV export guards against spreadsheet formula
  injection, clipboard fallback for the HTTP page.

### 2.2 Authentication — Cognito (`infra/template.yaml`)

- **User pool** `office-attendance-users`, tier **Essentials**, deletion protection on.
- **MFA is mandatory** (`MfaConfiguration: ON`) and **authenticator apps only**
  (`SOFTWARE_TOKEN_MFA`). No SMS, no email codes — both cost money.
- **No self sign-up.** Admins create users (`scripts/create-user.sh`); Cognito's free built-in email
  sends the temporary password (~50 emails/day limit).
- **Password policy:** 12+ characters, upper, lower, number, symbol; last 5 passwords can't be reused;
  temporary passwords expire in 7 days.
- **Account recovery is admin-only**, and email changes only take effect after verification —
  so a stolen session can't change the email and reset the password.
- **App client** (public SPA, no secret): only SRP password login + refresh tokens;
  user-existence errors hidden; access/ID tokens 30/60 minutes, refresh 12 hours; token revocation on.
- **Group** `admins` → shows the Report page and unlocks the admin API.

#### Login flow

```mermaid
sequenceDiagram
    participant U as User
    participant A as Angular (Amplify)
    participant C as Cognito
    participant P as Authenticator app

    U->>A: user ID + password
    A->>C: SRP sign-in (password never sent in clear)
    alt first login
        C-->>A: NEW_PASSWORD_REQUIRED
        U->>A: new password
        A->>C: confirm new password
        C-->>A: MFA setup (Amplify may ask to choose → app auto-picks TOTP)
        A->>C: associate software token
        C-->>A: secret
        A-->>U: QR code + setup key
        U->>P: scan QR
        P-->>U: 6-digit code
        U->>A: code
        A->>C: verify + finish
    else every later login
        C-->>A: TOTP code required
        P-->>U: 6-digit code
        U->>A: code
        A->>C: confirm code
    end
    C-->>A: access / ID / refresh tokens
    A-->>U: dashboard
```

### 2.3 API — Lambda (`backend/src/attendance/`)

One Python 3.13 arm64 function (`office-attendance-api`, 128 MB, 10 s) behind a **Function URL**.
The browser calls it directly over HTTPS; the URL's **CORS** allows only the S3 website origin.

| Module | Job |
|---|---|
| `handlers.py` | Entry point + tiny router (method + path), JSON logging (no tokens) |
| `auth.py` | Verifies the Cognito **access token**: shape/size pre-check, RS256 signature via cached JWKS (refetch at most every 5 min on unknown key), `iss`, `exp`, `token_use == access`, `client_id` |
| `service.py` | Business rules: sign in/out, worked minutes, history range ≤ 62 days, admin check |
| `repository.py` | DynamoDB access with conditional writes |
| `timeutil.py` | Time-zone-aware helpers (`zoneinfo`), UTC timestamps |
| `responses.py` | JSON responses and the error envelope |

**Routes** (all need a valid access token; identity comes **only** from the token):

| Method | Path | Result |
|---|---|---|
| GET | `/api/attendance/today` | Today's record, or `{status: "NOT_SIGNED_IN"}` |
| POST | `/api/attendance/sign-in` | `201`; `409` if already signed in today |
| POST | `/api/attendance/sign-out` | `200` with worked minutes; `409` if not signed in or already out |
| GET | `/api/attendance/history?from=&to=` | Caller's records (≤ 62 days, strict dates) |
| GET | `/api/admin/attendance?date=` | Everyone for a day; `403` unless in `admins` |

Errors are always `{"error": {"code": "...", "message": "..."}}` — never stack traces.
Unauthenticated requests get `401` before any routing (no path probing).

#### A Sign In, end to end

```mermaid
sequenceDiagram
    participant A as Angular
    participant L as Lambda
    participant J as Cognito JWKS
    participant D as DynamoDB

    A->>L: POST /api/attendance/sign-in (Bearer token)
    L->>L: token shape check
    L->>J: signing keys (only on cold start / key rotation)
    L->>L: verify signature, issuer, expiry, token_use, client_id
    L->>L: now (server clock, UTC) → work date in Asia/Kolkata
    L->>D: PutItem if attribute_not_exists(userId)
    alt first sign-in today
        D-->>L: ok
        L-->>A: 201 record
    else already signed in
        D-->>L: ConditionalCheckFailed
        L-->>A: 409 "You already signed in at 09:12."
    end
```

### 2.4 Data — DynamoDB

Table **`office-attendance-Attendance`** (provisioned 5 RCU / 5 WCU, GSI 5/5 — well under the free 25/25;
AWS-owned-key encryption; deletion protection on; no PITR since it's billed).

| Key | Value |
|---|---|
| Partition key `userId` | Cognito `sub` (stable user ID) |
| Sort key `workDate` | `YYYY-MM-DD` in the **office time zone** (`Asia/Kolkata`) |
| GSI `byDate` | PK `workDate`, SK `userId` → admin daily report |

Item: `userId, workDate, username, signInAt, signOutAt?, workedMinutes?, tz, createdAt`
(timestamps ISO-8601 UTC, always set by the server).

**One sign-in and one sign-out per user per day** is enforced by the database itself:
- sign-in: `attribute_not_exists(userId)`
- sign-out: `attribute_exists(signInAt) AND attribute_not_exists(signOutAt)`

The day boundary is midnight in the office time zone (23:59 IST counts for today, 00:01 IST for tomorrow).

---

## 3. Security model

| Threat | Defence |
|---|---|
| Stolen password | Mandatory authenticator code (TOTP) |
| Faked identity / editing someone else's record | User ID taken only from the verified token, never from the request |
| Forged or expired tokens | Signature + issuer + expiry + token type + client checks on every request |
| Non-admin reading everyone's data | API checks the `admins` group (UI hides it too) |
| Double sign-in / sign-out, client clock tricks | Conditional writes; server-side timestamps |
| Other websites calling the API from a browser | CORS allows only the app's own origin |
| Token leaking to other hosts | Interceptor only attaches it to the API URL |
| Lost phone | `scripts/reset-mfa.sh`: removes the authenticator, replaces the password with a one-time password, signs out all sessions |
| Account takeover via email change | Admin-only recovery; email changes need verification |
| Flood of junk requests | Cheap token pre-check, rate-limited key refresh, account-wide Lambda cap of 10, documented kill switch |
| Lambda too powerful | IAM: only Get/Put/Update/Query on its table + its own logs, capped by a permissions boundary |
| CI credentials abused | See §4: OIDC, main branch only, boundary, no third-party code after credentials load |

---

## 4. Build and deploy (CI/CD)

```mermaid
flowchart LR
    Dev["Developer / Claude<br/>feature branch"] -->|pull request| CI
    subgraph GH["GitHub · Tarak2903/office-attendance"]
        CI["ci.yml<br/>backend · frontend · infra<br/>(no AWS access)"]
        MAIN["main<br/>(protected: CI must pass)"]
        DEP["deploy.yml"]
    end
    CI -->|green → squash merge| MAIN --> DEP
    DEP -->|"1. build Angular, package Lambda<br/>(no credentials yet)"| DEP
    DEP -->|"2. OIDC token"| ROLE["IAM role<br/>office-attendance-github-deploy"]
    ROLE -->|"3. sam deploy"| STACK["CloudFormation<br/>office-attendance-app"]
    ROLE -->|"4. s3 sync + config.json + CSP"| S3["S3 website bucket"]
```

- **CI (`ci.yml`)** on every PR: `ruff` + `pytest` (≥ 85 % coverage), `ng lint` + `ng test` +
  `ng build`, `sam validate --lint` + `cfn-lint`. Branch protection makes all three required.
- **Deploy (`deploy.yml`)** on merge to `main` (docs-only changes skip it):
  1. Build the Angular app and package the Lambda **before** AWS credentials exist in the job.
  2. Get short-lived AWS credentials through **OIDC**. The role trusts only
     `repo:Tarak2903@194971807/office-attendance@1479655399:ref:refs/heads/main` (GitHub's immutable,
     rename-proof form) — no AWS keys stored anywhere.
  3. `scripts/deploy-backend.sh` → `sam deploy` of the app stack.
  4. `scripts/deploy-frontend.sh` → writes `config.json` from stack outputs, injects the CSP, syncs to S3
     (hashed bundles cached 1 year; `index.html`/`config.json` never cached).
- **Deploy role limits:** scoped to `office-attendance-*` resources. Any role it creates must carry
  the permissions boundary `office-attendance-lambda-boundary`, and only the basic Lambda logging
  policy may be attached — so a bad commit can't create an admin role. Actions are pinned to commit SHAs.
- **Lambda packaging without Docker:** `scripts/package-backend.sh` downloads Linux arm64 / Python 3.13
  wheels with pip `--platform`, verified against `backend/src/requirements.lock` hashes.

The same scripts work from a laptop (`bash scripts/deploy-backend.sh && bash scripts/deploy-frontend.sh`).

---

## 5. Infrastructure as code

| Stack | Template | Contents | Deployed by |
|---|---|---|---|
| `office-attendance-bootstrap` | `infra/bootstrap.yaml` | GitHub OIDC provider, deploy role, Lambda permissions boundary, $5 budget | Once, from a laptop (`scripts/deploy-bootstrap.sh`) |
| `office-attendance-app` | `infra/template.yaml` (AWS SAM) | S3 website bucket + policy, Cognito pool/client/group, DynamoDB table, Lambda + Function URL + log group | Every merge to `main` |

The user pool and table have `DeletionPolicy: Retain` and deletion protection, so deleting the stack
never destroys users or attendance history by accident.

**Stack outputs (current):**

| Output | Value |
|---|---|
| FrontendUrl | http://office-attendance-site-053578820578.s3-website.ap-south-1.amazonaws.com |
| ApiUrl | https://zdoepgcm3jtpuiyr3dmnaowsv40gwyia.lambda-url.ap-south-1.on.aws/api |
| UserPoolId / ClientId | `ap-south-1_3t0QUhkAt` / `5nvgjmvjhkoj6q2ht0p0vqatjf` |
| Table / Function | `office-attendance-Attendance` / `office-attendance-api` |

---

## 6. Cost

Designed to cost **$0/month**:

| Service | Free allowance (always free) | Expected use |
|---|---|---|
| Cognito Essentials | 10,000 monthly active users | an office's staff |
| Lambda | 1M requests + 400,000 GB-s / month | a few thousand requests |
| DynamoDB | 25 RCU / 25 WCU / 25 GB | 10 / 10 / KBs |
| S3 | small storage/requests | a few MB site |
| CloudWatch Logs | 5 GB | tiny, kept 7 days |
| GitHub Actions | unlimited on public repos | ~2–3 min per deploy |

The $5 budget alarm is the safety net.

---

## 7. Operations (summary — details in `docs/RUNBOOK.md`)

| Task | How |
|---|---|
| Add employee / admin | `bash scripts/create-user.sh <id> <email> [--admin]` |
| Lost phone | `bash scripts/reset-mfa.sh <id>` (gives a one-time password to hand over in person) |
| Forgot password | `admin-set-user-password … --no-permanent` (recovery is admin-only) |
| Check everything works | `python3 -I scripts/e2e_smoke.py` (creates and deletes a throwaway user; 29 checks) |
| API logs | `aws logs tail /aws/lambda/office-attendance-api --follow` |
| Emergency stop for the API | `aws lambda put-function-concurrency --function-name office-attendance-api --reserved-concurrent-executions 0` |
| Roll back | Revert the bad commit in a PR and merge |

---

## 8. Decisions and trade-offs

| Decision | Reason | Trade-off |
|---|---|---|
| **S3 website over HTTP, no CloudFront** | AWS required account verification before allowing CloudFront; the owner chose not to wait | Page isn't encrypted (could be tampered with on untrusted Wi-Fi), browser shows "Not secure", no security headers. Logins and API calls are still HTTPS. To get HTTPS: verify the account with AWS Support and put CloudFront back in front of the bucket. |
| **GitHub Actions deploys directly, no CodeBuild** | Account's CodeBuild quota was 0; Actions is free for public repos | The GitHub role holds deploy permissions (mitigated by OIDC main-only trust, scoping and the permissions boundary). |
| **Function URL instead of API Gateway** | API Gateway isn't always-free | Auth is done in code (fully tested); no built-in rate limiting. |
| **No reserved concurrency** | Account's total Lambda concurrency is 10, so none can be reserved | The account limit itself caps the API at 10 parallel requests. |
| **Authenticator app only** | SMS and email OTP cost money | Lost phones need an admin reset. |
| **Admin-only recovery** | Blocks token → email change → password reset takeover | No self-service "forgot password". |
| **Cognito default email** | Free | ~50 emails/day; may land in spam. |
| **Provisioned DynamoDB** | Always-free covers provisioned, not on-demand | Fixed 5/5 capacity — plenty for an office. |

---

## 9. Repository map

```
.
├── CLAUDE.md                 project brief and rules
├── .github/workflows/
│   ├── ci.yml                PR checks (backend, frontend, infra)
│   └── deploy.yml            main → OIDC → deploy scripts
├── infra/
│   ├── bootstrap.yaml        OIDC provider, deploy role, permissions boundary, budget
│   ├── template.yaml         SAM app stack
│   └── samconfig.toml
├── backend/
│   ├── src/attendance/       handlers, auth, service, repository, timeutil, responses
│   ├── src/requirements.*    PyJWT[crypto] (+ hash-pinned lock)
│   └── tests/                pytest + moto (60 tests, ~99 % coverage)
├── frontend/                 Angular app (src/app/core, pages, shared; 43 Vitest tests)
├── scripts/                  deploy, packaging, user admin, smoke test
└── docs/
    ├── ARCHITECTURE.md       this file
    ├── RUNBOOK.md            day-to-day operations
    └── PROGRESS.md           build log
```
