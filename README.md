# Office Attendance — backend repo

> **Two repositories.** This one holds the backend (Python Lambda, Cognito, DynamoDB, S3 bucket, CI/CD roles).
> The Angular site lives in **office-attendance-frontend**. Admins manage users (invite, resend, reset a lost
> authenticator) from the app's **Users** page, so `scripts/create-user.sh` / `reset-mfa.sh` are only a fallback
> (e.g. creating the very first admin). The build-kit notes below pre-date the split.

Drop these files into an empty folder, fill in one config file, and Claude Code builds,
deploys and wires up CI/CD for the whole app.

**What you get at the end**
- Angular site (stored in a private S3 bucket, served over HTTPS by CloudFront)
- Login: user ID + password, then a 6-digit code from **Google Authenticator** (or any authenticator app)
- Dashboard with **Sign In / Sign Out**, history, and an admin report
- Python Lambda backend + DynamoDB, defined in AWS SAM
- GitHub Actions → AWS CodeBuild deploys on every merge to `main` (no AWS keys stored in GitHub)
- Every AWS service used sits inside AWS's **always-free** monthly allowances

---

## What's in this kit

| File | Purpose |
|---|---|
| `CLAUDE.md` | The project brief Claude Code reads automatically: architecture, free-tier rules, API, conventions |
| `.claude/commands/build-all.md` | `/build-all` — runs every phase start to finish |
| `.claude/commands/00-preflight.md` … `04-verify.md` | `/00-preflight`, `/01-backend`, `/02-frontend`, `/03-cicd`, `/04-verify` — one phase at a time |
| `.claude/agents/security-reviewer.md` | A subagent that audits IAM, auth, cost and code before hand-over |
| `.claude/settings.json` | Permissions: safe commands run freely, pushes/IAM/user changes ask you, dangerous ones blocked |
| `project.env.example` | The only file you fill in (no secrets in it) |

---

## Free-tier design (why it's built this way)

| Piece | Service | Always-free allowance |
|---|---|---|
| Login + MFA | Cognito (Essentials) | 10,000 monthly active users |
| Authenticator codes | Standard TOTP — works with Google/Microsoft Authenticator | No library or Google account needed |
| Invite / password-reset emails | Cognito's built-in email | ~50 emails/day |
| Backend | Lambda + Function URL (no API Gateway) | 1M requests/month |
| Database | DynamoDB, provisioned 5/5 capacity | 25 GB + 25 read/write units |
| Website | S3 + CloudFront | CloudFront free allowance; site is a few MB |
| Builds | CodeBuild, small instance | 100 build minutes/month (~15–20 deploys) |
| CI | GitHub Actions | Free for public repos; private repos get a monthly free quota |

Deliberately **not** used because they aren't free: API Gateway, email/SMS codes (SES/SNS),
on-demand DynamoDB, backups (PITR), NAT/VPC. A $5 budget alarm is added as a safety net.

**Important:** new AWS accounts on the **Free plan** are closed by AWS after 6 months unless you
upgrade to the **Paid plan**. Upgrading keeps all the always-free allowances above, so the app still
costs $0. Upgrade before the end date (Claude will tell you the date during preflight).

---

## Your one-time setup

See the step-by-step guide Claude gave you in chat. In short:
1. Create an AWS account, then an IAM user with an access key, and run `aws configure`.
2. Run `gh auth login`.
3. Copy the contents of this kit into an empty folder, `cp project.env.example project.env`, fill it in.
4. `claude` → `/build-all`.

**Claude pauses for you only to:** confirm the AWS account, approve pushes/merges/IAM/user creation,
confirm the AWS Budgets email, and do the final browser test (scan the QR with Google Authenticator).

If you close the terminal midway, run `/build-all` again — it reads `docs/PROGRESS.md` and resumes.

## Lost phone?
An admin opens **Users → Reset authenticator** in the app (or runs `scripts/reset-mfa.sh <username>`); that user
scans a fresh QR at next login.
Tip for users: Google Authenticator can back up codes to their Google account, so a new phone
restores them automatically.
