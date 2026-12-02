# Progress

## Phase checklist
- [x] Phase 0 — Preflight
- [x] Phase 1 — Backend + SAM app stack + first admin
- [x] Phase 2 — Angular frontend
- [x] Phase 3 — CI/CD (GitHub Actions OIDC → CodeBuild) + budget
- [x] Phase 4 — Smoke test, security review, runbook

## Phase 0 — Preflight (2026-12-01)
- AWS account `053578820578`, region `ap-south-1`, profile `default` (confirmed by user).
- Account plan: **PAID / ACTIVE** (no Free-plan 6-month end date applies; always-free allowances still apply).
- Tools: aws-cli 2.43.0, Python 3.14.7 (`python`), pip 26.2.1, node v26.14.0, npm 11.21.3, git 2.56.1, gh 2.106.0, sam (pip).
- No Docker locally: the backend is packaged with arm64 / py3.13 manylinux wheels (`scripts/package-backend.sh`)
  instead of `sam build --use-container`. The same script runs in CodeBuild.
- GitHub: `Tarak2903/office-attendance` (public). User approved deploys/pushes/merges up-front and branch protection on `main`.

## Phase 1 — Backend + app stack (2026-12-01)
- Python 3.13 arm64 Lambda (`backend/src/attendance`): router, Cognito access-token verification
  (PyJWT + cached JWKS; iss/exp/token_use/client_id), conditional sign-in/out writes, history (≤62 days),
  admin report via GSI `byDate`. 52 pytest+moto tests, 99.6% coverage.
- Stack `office-attendance-app` deployed (SAM). Outputs:
  - FrontendUrl: http://office-attendance-site-053578820578.s3-website.ap-south-1.amazonaws.com
  - ApiUrl: https://zdoepgcm3jtpuiyr3dmnaowsv40gwyia.lambda-url.ap-south-1.on.aws/api
  - UserPoolId `ap-south-1_3t0QUhkAt`, UserPoolClientId `5nvgjmvjhkoj6q2ht0p0vqatjf`
  - Table `office-attendance-Attendance`, function `office-attendance-api`, bucket `office-attendance-site-053578820578`
- First admin `admin` created and added to `admins`; temporary password emailed by Cognito.
- **Deviations from the original plan (owner-approved):**
  - AWS blocked CloudFront until the account is verified by Support. Owner chose **S3 website hosting
    over HTTP** and dropped CloudFront (risks explained; see CLAUDE.md §2.1). Consequently: no
    X-Origin-Verify header; Function URL called directly with CORS locked to the site origin.
  - Account Lambda concurrency limit is 10, so reserved concurrency can't be set (parameter defaults to 0;
    the account limit caps the function at 10 anyway).
  - No Docker locally: `scripts/package-backend.sh` vendors arm64/py3.13 wheels instead of `sam build`.
- Two failed first deploys were rolled back; the leftover empty stack shell and empty table were deleted
  with the owner's confirmation.
- Leftover, unused: SSM SecureString `/office-attendance/origin-verify-secret` (from the CloudFront design;
  free, harmless — can be deleted on request).

## Phase 2 — Angular frontend (2026-12-01)
- Angular 22.3 (standalone, signals, zoneless, Vitest) + aws-amplify 6.22 (Auth only) + qrcode.
- Login state machine over Amplify `signInStep`: new password → TOTP setup (QR + copyable key; setup
  selection auto-answers `TOTP`) → TOTP code → done. Pages: /login, /new-password, /mfa, /dashboard
  (live clock, one primary button), /history, /admin (counts + CSV with formula-injection guard),
  /settings (move to a new phone, change password). Guards: auth, admin, guest, pending-step.
- Interceptor attaches the access token only to the configured API base URL; 401 → sign out.
- Runtime `/config.json` from stack outputs (`scripts/write-frontend-config.sh`); `scripts/deploy-frontend.sh`
  builds, injects the CSP `<meta>` (S3 websites can't send headers) and syncs to S3 with cache headers.
- Gates: `ng lint` ✅, `ng test --no-watch` ✅ 43 tests, `ng build --configuration production` ✅ (~113 kB transferred).
- Published to the FrontendUrl above. Clipboard copy has a non-HTTPS fallback; Amplify SRP uses only
  `crypto.getRandomValues`, which works over HTTP.
- Local `ng serve` against the real API isn't wired up (Function URL CORS only allows the S3 origin).

## Phase 3 — CI/CD (2026-12-01)
- Stack `office-attendance-bootstrap`: GitHub OIDC provider; role `office-attendance-github-deploy`
  (trust: `repo:Tarak2903/office-attendance:ref:refs/heads/main`, aud `sts.amazonaws.com`; may only put
  `source/*`, start/read the one CodeBuild project, read its logs); role `office-attendance-codebuild`
  (scoped to `office-attendance-*` resources; `*` only where AWS has no resource-level permissions);
  CodeBuild `office-attendance-deploy` (general1.small x86, AL2023 standard 6.0, 15-min timeout, S3 cache);
  artifacts bucket `office-attendance-artifacts-053578820578` (source/ expires 14 d); budget
  `office-attendance-monthly` ($5; alerts at 20/80/100 % actual + 100 % forecast).
- Repo variables: AWS_REGION, AWS_DEPLOY_ROLE_ARN, ARTIFACTS_BUCKET, CODEBUILD_PROJECT, SITE_URL.
- `ci.yml` (PRs: backend / frontend / infra jobs, no AWS access) and `deploy.yml` (main → OIDC → zip to S3
  → CodeBuild → poll; skips docs-only changes to save build minutes).
- **You must:** confirm the AWS Budgets subscription email if one arrives.
- Fix: GitHub now issues **immutable OIDC subjects** for new repos
  (`repo:Tarak2903@194971807/office-attendance@1479655399:ref:refs/heads/main`). The deploy role trusts
  exactly that (rename-proof); `scripts/deploy-bootstrap.sh` reads the prefix from GitHub's API.
- **Blocker (AWS side):** this new account's CodeBuild quota "Concurrently running builds for
  Linux/Small" is 0 (AWS default is 1), so `StartBuild` fails. Requested an increase to 1 via Service
  Quotas on 2026-12-01 (request `f20b7ce6748841f78bf378b728195735yh2IRrm0`, PENDING). Until approved,
  deploy from a laptop with `scripts/deploy-backend.sh && scripts/deploy-frontend.sh`.
- **Change (owner-approved): CodeBuild dropped.** Deploys now run directly in GitHub Actions
  (`deploy.yml`: OIDC → `deploy-backend.sh` → `deploy-frontend.sh`). The bootstrap stack now holds only
  the OIDC provider, the deploy role (which carries the scoped deploy permissions the CodeBuild role had)
  and the budget. CodeBuild project/role/log group and the artifacts bucket were removed. Repo variables
  are now AWS_REGION, AWS_DEPLOY_ROLE_ARN, PROJECT_NAME, OFFICE_TZ, SITE_URL. The pending CodeBuild
  quota request is harmless and can be ignored.

## Phase 4 — Verification and hardening (2026-12-02)
- `scripts/e2e_smoke.py` (live): **29/29 checks pass** — SRP password login → authenticator setup →
  code-only re-login; every API rule (401/201/409/200/409/400/403, identity from token); CORS; lost-phone
  reset (old password rejected, sessions revoked, new password + new QR forced); website, CSP meta,
  config.json, deep links, bucket listing denied. Throwaway user + data always deleted.
- Security review (subagent): 0 HIGH, 5 MEDIUM, 8 LOW. Fixed:
  - MEDIUM deploy-role privilege escalation → IAM permissions boundary `office-attendance-lambda-boundary`
    required on every role the deploy role creates/edits; only AWSLambdaBasicExecutionRole may be attached;
    boundary removal denied. Lambda role verified carrying the boundary.
  - MEDIUM third-party code with AWS creds → deploy.yml builds/packages before `configure-aws-credentials`;
    Lambda deps hash-pinned (`backend/src/requirements.lock`, `--require-hashes`); deploy actions pinned to SHAs.
  - MEDIUM token → account takeover → recovery `admin_only`, email changes need verification, access token 30 min.
  - MEDIUM MFA reset left password valid → `reset-mfa.sh` also sets a one-time password + global sign-out.
  - MEDIUM no throttle → token shape/size pre-check, JWKS refetch limited to once per 5 min on unknown kid,
    emergency kill switch documented. CloudWatch alarms offered (new resource type → needs owner OK).
  - LOW: narrowed site-bucket S3 actions, `persist-credentials: false`, anti-framing guard in main.ts.
  - Accepted LOW: username in API logs (7-day retention, useful audit trail).
- `docs/RUNBOOK.md`: URLs, user admin, lost phone, forgot password, deploy/rollback, logs, kill switch, cost, teardown.

## Admin Users page + two-repo split (2026-12-02)
- **Admin user management in the app** (no more running scripts): new backend routes `GET/POST /api/admin/users`,
  `POST /api/admin/users/resend-invite`, `POST /api/admin/users/reset-mfa` (`backend/src/attendance/admin_users.py`,
  admin-only, cannot reset yourself, one-time password returned once). Lambda role gets nine `cognito-idp` admin
  actions scoped to the pool; the permissions boundary allows the same list. Frontend: `/admin/users` page.
  `scripts/create-user.sh` / `reset-mfa.sh` stay as a fallback (first admin).
- **Two repos:** `office-attendance-backend` (this repo, renamed from `office-attendance`) and
  `office-attendance-frontend` (history preserved via `git subtree split`). The frontend has its own CI and Deploy
  workflow and a separate least-privilege role `office-attendance-github-deploy-frontend` (read stack outputs +
  write the site bucket only), created by the bootstrap stack.
- **You must do (once), in this order:**
  1. `bash scripts/deploy-bootstrap.sh` (adds the frontend role, updates the boundary).
  2. Set the frontend repo variables (`AWS_REGION`, `AWS_DEPLOY_ROLE_ARN` = `FrontendDeployRoleArn` output,
     `PROJECT_NAME`, `OFFICE_TZ`, `SITE_URL`), then push the frontend repo's `main`.
  3. Merge the backend PR (deploys the new API), then the frontend repo deploys the Users page.
