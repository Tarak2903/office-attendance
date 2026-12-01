---
description: Phase 0 — check tools, credentials, config and AWS account plan; init git + GitHub repo
---

Run Phase 0 of the attendance project. Follow CLAUDE.md strictly.

## Steps

1. **Config**: if `project.env` is missing, copy `project.env.example` to `project.env`, then stop and
   ask the user to fill it in (list each field in one line). Otherwise load it and echo the
   non-secret values back as a short table.

2. **Tooling** — check each, and install what's missing where you safely can (ask before using sudo):
   `aws` (v2), `sam`, `python3` (≥ 3.12), `pip`, `node` (current LTS) + `npm`, `git`, `gh`.
   Print a ✓/✗ table with versions.

3. **AWS identity**: `aws sts get-caller-identity --profile $AWS_PROFILE`.
   - If it fails, tell the user to run **one** of these themselves and come back:
     `aws configure --profile <name>` (access key of an IAM user with admin rights for setup) or
     `aws configure sso` then `aws sso login --profile <name>`. Do not ask for keys in chat.
   - Show account ID + region and ask the user to confirm it's the right account.

4. **GitHub identity**: `gh auth status`. If not logged in, ask the user to run `gh auth login`
   (HTTPS, browser) and come back.

5. **Repo**: `git init -b main` if needed, ensure `.gitignore` covers `project.env`, create
   `docs/PROGRESS.md`, first commit. Then (ask first) `gh repo create $GITHUB_OWNER/$GITHUB_REPO
   --$GITHUB_REPO_VISIBILITY --source . --push`.

6. **Account plan check**: run `aws freetier get-account-plan-state` (if the CLI supports it) to see
   whether the account is on the **Free plan** or **Paid plan** and when it expires. If Free plan,
   tell the user plainly: AWS closes Free-plan accounts after 6 months (or when credits run out)
   unless upgraded; upgrading keeps every always-free allowance this app relies on, so they should
   upgrade before the end date. Record the date in docs/PROGRESS.md.

## Done when
All checks are ✓, account plan noted, repo exists on GitHub, PROGRESS.md updated.
