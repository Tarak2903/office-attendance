# Runbook — Office Attendance

Everything runs in AWS account `053578820578`, region `ap-south-1` (Mumbai).
This is the **backend** repo (Cognito, Lambda API, DynamoDB, S3 bucket, CI/CD roles). The Angular site is in the
separate **office-attendance-frontend** repo. Commands below run from this repo's root in Git Bash, with your AWS
profile set in `project.env`.

## URLs

| What | Where |
|---|---|
| App (for employees) | http://office-attendance-site-053578820578.s3-website.ap-south-1.amazonaws.com |
| API (called by the app) | https://zdoepgcm3jtpuiyr3dmnaowsv40gwyia.lambda-url.ap-south-1.on.aws/api |
| Backend code + deploys | https://github.com/Tarak2903/office-attendance-backend (Actions tab) |
| Frontend code + deploys | https://github.com/Tarak2903/office-attendance-frontend (Actions tab) |

> The app is served over **HTTP** (S3 website hosting, chosen to avoid waiting for CloudFront account
> verification). Logins and API calls are encrypted, but the page itself is not: ask staff to use it
> on the office network or mobile data rather than public Wi-Fi. To move to HTTPS later, ask AWS
> Support to verify the account for CloudFront and reintroduce it (see CLAUDE.md §2.1).

## People

**Day to day, use the app:** sign in as an admin → **Users**. There you can invite an employee (optionally as admin),
resend an expired invite, and reset a lost authenticator (the one-time password is shown once, on screen). No
scripts needed.

The scripts and CLI commands below are the **fallback** — needed for the very first admin (nobody can sign in yet),
or if the app is down.

**Add an employee (script)** — Cognito emails them a temporary password (check spam; ~50 emails/day limit):
```bash
bash scripts/create-user.sh <user-id> <email>            # regular employee
bash scripts/create-user.sh <user-id> <email> --admin    # can see the daily report
```
On first login they set a new password and scan a QR code with Google/Microsoft Authenticator.

**Make an existing user admin / remove admin:**
```bash
POOL=ap-south-1_3t0QUhkAt
aws cognito-idp admin-add-user-to-group      --user-pool-id $POOL --username <user-id> --group-name admins
aws cognito-idp admin-remove-user-from-group --user-pool-id $POOL --username <user-id> --group-name admins
```
Group changes apply within 30 minutes (access-token lifetime) or at their next sign-in.

**Lost phone** (app: Users → *Reset authenticator*; script below) — removes their authenticator, replaces their password with a one-time password, and
signs them out everywhere. The one-time password is printed in **your** terminal: give it to them in
person or by phone (not by email/chat). At login they set a new password and scan a new QR code.
```bash
bash scripts/reset-mfa.sh <user-id>
```
If they still have the old phone, they can do it themselves: **Settings → Move to a new phone**.

**Forgot password** — self-service reset is switched off on purpose (recovery is admin-only, so a stolen
session can't hijack an account by changing the email). Give them a one-time password in person:
```bash
aws cognito-idp admin-set-user-password --user-pool-id ap-south-1_3t0QUhkAt --username <user-id>   --password '<one-time password, 12+ chars with upper/lower/number/symbol>' --no-permanent
```
They keep their authenticator; at login they enter the one-time password, choose a new one, then their code.

**Invite expired (temporary password older than 7 days, never logged in)** — resend it:
```bash
aws cognito-idp admin-create-user --user-pool-id ap-south-1_3t0QUhkAt --username <user-id> --message-action RESEND
```

**Someone leaves** — disable (keeps their history) and sign out:
```bash
aws cognito-idp admin-disable-user        --user-pool-id ap-south-1_3t0QUhkAt --username <user-id>
aws cognito-idp admin-user-global-sign-out --user-pool-id ap-south-1_3t0QUhkAt --username <user-id>
```

## Deploying

Two repos, two independent pipelines:

- **Backend repo (this one):** open a PR → CI (`backend`, `infra`) must pass → squash-merge → `Deploy` workflow
  (GitHub Actions → OIDC → `deploy-backend.sh`). Changes the API, Cognito, DynamoDB, IAM.
- **Frontend repo:** same flow with its own CI (`frontend`) and `Deploy` workflow (→ `scripts/deploy.sh`), using a
  separate, least-privilege role that can only read the stack outputs and write to the site bucket.
- A feature that needs both (like the Users page) is two PRs: merge/deploy the **backend first**.
- Docs-only changes don't deploy.
- **Manual re-deploy:** GitHub → Actions → Deploy → *Run workflow*, or `gh workflow run deploy.yml --ref main`.
- **From a laptop:** `bash scripts/deploy-backend.sh` here; `bash scripts/deploy.sh` in the frontend repo.
- **Roll back:** `git revert <bad-commit>` in a PR and merge (preferred), or check out the last good commit
  locally and run that repo's deploy script. DynamoDB data and users are never touched by a deploy.

## Checking health

- **Smoke test** (creates and deletes a throwaway user, ~1 minute):
  `pip install -r scripts/requirements-e2e.txt && python3 -I scripts/e2e_smoke.py`
- **API logs** (7-day retention): `aws logs tail /aws/lambda/office-attendance-api --since 1h --follow`
  — one JSON line per request with method, path, status, username, duration. No tokens are logged.
- **Deploy logs:** GitHub → Actions → Deploy → latest run.
- **Today's attendance in raw form:** the app's **Report** page (admins), or
  `aws dynamodb query --table-name office-attendance-Attendance --index-name byDate --key-condition-expression "workDate = :d" --expression-attribute-values '{":d":{"S":"2026-12-02"}}'`

## Emergency: API under attack or costs spiking

The API is a public HTTPS URL (every request still needs a valid login token). If something floods it,
switch the API off instantly — the website stays up but sign-in/out pauses:
```bash
aws lambda put-function-concurrency --function-name office-attendance-api --reserved-concurrent-executions 0
```
Turn it back on with `aws lambda delete-function-concurrency --function-name office-attendance-api`.
The $5 budget alarm is the early warning. Optional (free, not set up): CloudWatch alarms on the
function's `Invocations`/`Throttles` with an SNS email — ask Claude to add them.

## Cost

Designed to stay at **$0** inside AWS always-free allowances: Cognito Essentials (10,000 monthly users),
Lambda (1M requests/month), DynamoDB provisioned 5+5 units (of 25 free), S3 (a few MB), CloudWatch logs
(7 days). GitHub Actions is free for public repos. A **$5/month budget** emails the budget address at
20 %, 80 % and 100 % actual, and 100 % forecast — confirm the AWS subscription email if one arrives.

Limits to know: the account's total Lambda concurrency is 10 (a hard cap on simultaneous API calls —
plenty for an office); Cognito's built-in email sends at most ~50 emails/day.

## Tearing everything down (irreversible — in this order)

1. Export anything you want to keep (the table contains all attendance history).
2. Empty the site bucket: `aws s3 rm s3://office-attendance-site-053578820578 --recursive`
3. Delete the app stack: `aws cloudformation delete-stack --stack-name office-attendance-app`
4. The user pool and table are **retained** on purpose and have deletion protection. To remove them:
   - `aws dynamodb update-table --table-name office-attendance-Attendance --no-deletion-protection-enabled`
     then `aws dynamodb delete-table --table-name office-attendance-Attendance`
   - `aws cognito-idp update-user-pool --user-pool-id ap-south-1_3t0QUhkAt --deletion-protection INACTIVE`
     (this call resets other pool settings it isn't given, which is fine when deleting) then
     `aws cognito-idp delete-user-pool --user-pool-id ap-south-1_3t0QUhkAt`
5. Delete the bootstrap stack (OIDC provider, deploy role, budget):
   `aws cloudformation delete-stack --stack-name office-attendance-bootstrap`
6. Optional leftovers: SSM parameter `/office-attendance/origin-verify-secret` (unused, free) and SAM's
   packaging stack `aws-sam-cli-managed-default` (empty its bucket first).
