---
description: Phase 3 — GitHub Actions (OIDC, no stored keys) → AWS CodeBuild pipeline, plus budget alarm
---

Run Phase 3. Branch `phase-3-cicd`. Follow CLAUDE.md §2, §6.

## How the pipeline works (explain this to the user in 4 lines when done)
PR → GitHub Actions runs lint + tests. Merge to main → GitHub Actions logs into AWS with a short-lived
OIDC token (no AWS keys stored in GitHub), zips the commit to an S3 artifacts bucket, starts the
CodeBuild project with that zip as source, and waits for it. CodeBuild deploys backend (SAM) and
frontend (S3 + CloudFront invalidation).

## 1. `infra/bootstrap.yaml` (CloudFormation, deployed once locally — ask first)
Parameters: `ProjectName`, `GitHubOwner`, `GitHubRepo`, `BudgetLimitUsd`, `BudgetAlertEmail`.
- `AWS::IAM::OIDCProvider` for `https://token.actions.githubusercontent.com`, client id
  `sts.amazonaws.com`. First check `aws iam list-open-id-connect-providers`; if it already exists,
  pass its ARN as a parameter and make creation conditional.
- **Artifacts bucket**: private, SSE, lifecycle expire `source/` after 14 days.
- **GitHubDeployRole**: trust only `token.actions.githubusercontent.com:sub` =
  `repo:${GitHubOwner}/${GitHubRepo}:ref:refs/heads/main` and `aud` = `sts.amazonaws.com`.
  Permissions ONLY: `s3:PutObject` on `artifacts/source/*`, `codebuild:StartBuild` +
  `codebuild:BatchGetBuilds` on the project, `logs:GetLogEvents` on its log group.
- **CodeBuildRole**: permissions to deploy the app stack: CloudFormation on `${ProjectName}-app*`,
  `ssm:GetParameter` on `/${ProjectName}/*`, and the services in the template (Lambda, DynamoDB, Cognito, S3, CloudFront, IAM role
  creation scoped to `${ProjectName}-*` with `iam:PassRole` limited to lambda.amazonaws.com, logs).
  Scope by resource name/prefix wherever the service supports it; comment where `*` is unavoidable.
- **CodeBuild project**: source type S3 (overridden per build), current Amazon Linux standard image
  (check the CodeBuild docs for the newest image that supports Python 3.13 and Node LTS), smallest
  compute `BUILD_GENERAL1_SMALL` (free-tier eligible — never larger), 15-min timeout, local + S3
  cache for npm/pip, CloudWatch logs with 7-day retention, `ORIGIN_VERIFY_SECRET` from SSM
  Parameter Store (Standard tier, `/${ProjectName}/origin-verify-secret`), env vars from parameters.
- **AWS::Budgets::Budget** monthly cost `BudgetLimitUsd` with email alerts at 20%, 80%, 100% actual
  and 100% forecasted.
- Outputs: `DeployRoleArn`, `ArtifactsBucket`, `CodeBuildProjectName`.

## 2. `buildspec.yml`
- install: runtimes python + nodejs; `pip install -r backend/requirements-dev.txt`; `npm ci --prefix frontend`.
  Confirm `sam` exists on the image; install if not.
- pre_build: run all quality gates from CLAUDE.md §6.7 (fail fast).
- build: `sam build` + `sam deploy --no-confirm-changeset --no-fail-on-empty-changeset` using samconfig;
  `scripts/write-frontend-config.sh` → `frontend/public/config.json`; `ng build --configuration production`.
- post_build (only if build succeeded): `aws s3 sync dist/... s3://$BUCKET --delete` with
  long cache for hashed files and `no-cache` for `index.html` and `config.json`; CloudFront
  invalidation for `/index.html` and `/config.json`; print `FrontendUrl`.

## 3. GitHub Actions
- `.github/workflows/ci.yml` — on `pull_request` and push to non-main branches: Python + Node setup with
  caching, backend gates, frontend gates, `sam validate --lint`. No AWS access.
- `.github/workflows/deploy.yml` — on push to `main` + `workflow_dispatch`;
  `permissions: { id-token: write, contents: read }`; `concurrency: deploy-main` (no cancel);
  `aws-actions/configure-aws-credentials` (pinned major) with `role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}`;
  `git archive --format=zip HEAD > src.zip`; upload to `s3://$ARTIFACTS_BUCKET/source/$GITHUB_SHA.zip`;
  `aws codebuild start-build --project-name ... --source-type-override S3 --source-location-override
  $BUCKET/source/$SHA.zip`; poll `batch-get-builds` every 15 s until done; on failure print the last
  100 log lines via `aws logs get-log-events` and exit 1. Write the frontend URL to the job summary.
- Repository **variables** (not secrets — nothing here is secret): `AWS_REGION`, `AWS_DEPLOY_ROLE_ARN`,
  `ARTIFACTS_BUCKET`, `CODEBUILD_PROJECT`. Set with `gh variable set` (ask first).
- Optional (ask): branch protection on `main` requiring the CI check.

## 4. Go live
Deploy bootstrap, set variables, push branch, open PR, wait for CI (`gh pr checks --watch`),
merge (ask), then `gh run watch` the deploy workflow. Tell the user to confirm the budget
subscription email AWS sends.

Update docs/PROGRESS.md.
