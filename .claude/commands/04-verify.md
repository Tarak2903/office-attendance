---
description: Phase 4 — automated end-to-end smoke test, security review, and hand-over checklist
---

Run Phase 4. Follow CLAUDE.md §6.

## 1. Automated smoke test — `scripts/e2e_smoke.py`
Run with `python3 -I` against the deployed stack (read outputs with boto3). Dev deps: boto3, pyotp,
requests, and an SRP helper (`pycognito`'s `AWSSRP`, or implement SRP per the Cognito docs).
1. Create throwaway user `e2e-<timestamp>` with an email the user controls is NOT needed — use
   `admin-create-user` with `MessageAction=SUPPRESS`, then `admin-set-user-password --permanent`.
2. SRP sign-in → expect `MFA_SETUP` → `associate_software_token` → generate code with `pyotp` →
   `verify_software_token` → respond to challenge → receive tokens. (Proves password + TOTP path.)
3. Call API via `${FrontendUrl}/api`: no token → 401; calling the raw Function URL directly (no
   origin header) → 403; `GET /today` → NOT_SIGNED_IN; `POST /sign-in` → 201; again → 409;
   `POST /sign-out` → 200; again → 409; `GET /history` contains today; `GET /admin/attendance` → 403.
4. Clean up: delete the user and its attendance item — always, in a `finally` block.
5. Check `FrontendUrl` returns 200 with HTML, `/config.json` returns valid JSON,
   `/some/deep/link` returns index.html, response has HSTS + CSP headers, and the S3 bucket URL
   itself is NOT publicly readable.
If the SRP/MFA automation fails twice, skip steps 1–3, say so, and rely on the manual checklist.

## 2. Security review
Spawn the `security-reviewer` subagent on the whole repo. Fix every HIGH/MEDIUM finding, re-run gates,
commit via PR.

## 3. Hand-over
Write `docs/RUNBOOK.md`: URLs, how to add/disable a user (`scripts/create-user.sh`,
`admin-disable-user`), how to reset a lost authenticator (`scripts/reset-mfa.sh`),
how to make someone admin, how to roll back (re-run deploy workflow on a previous commit), where logs
are, cost notes, how to tear everything down (in order, with confirmation).

Then give the user this manual checklist (they do it in a browser, ~5 min):
- [ ] Open FrontendUrl, log in as the admin with the emailed temp password, set a new password.
- [ ] Scan the QR with Google Authenticator, enter the 6-digit code → reach dashboard.
- [ ] Sign In, then Sign Out; check History and Admin pages.
- [ ] Log out and back in using the code from the app.
- [ ] Run `scripts/reset-mfa.sh <user>` on a test user and confirm they're asked to scan a new QR.
- [ ] Add one employee with `scripts/create-user.sh` and repeat with their account.
