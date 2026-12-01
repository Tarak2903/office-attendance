# Progress

## Phase checklist
- [x] Phase 0 — Preflight
- [ ] Phase 1 — Backend + SAM app stack + first admin
- [ ] Phase 2 — Angular frontend
- [ ] Phase 3 — CI/CD (GitHub Actions OIDC → CodeBuild) + budget
- [ ] Phase 4 — Smoke test, security review, runbook

## Phase 0 — Preflight (2026-12-01)
- AWS account `053578820578`, region `ap-south-1`, profile `default` (confirmed by user).
- Account plan: **PAID / ACTIVE** (no Free-plan 6-month end date applies; always-free allowances still apply).
- Tools: aws-cli 2.43.0, Python 3.14.7 (`python`), pip 26.2.1, node v26.14.0, npm 11.21.3, git 2.56.1, gh 2.106.0, sam (pip).
- No Docker locally: the backend is packaged with arm64 / py3.13 manylinux wheels (`scripts/package-backend.sh`)
  instead of `sam build --use-container`. The same script runs in CodeBuild.
- GitHub: `Tarak2903/office-attendance` (public). User approved deploys/pushes/merges up-front and branch protection on `main`.
