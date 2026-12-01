#!/usr/bin/env bash
# Package the Lambda and deploy the SAM app stack. Same script locally and in GitHub Actions.
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION OFFICE_TZ

# --skip-package: CI packages earlier, before AWS credentials are loaded.
if [[ "${1:-}" != "--skip-package" ]]; then
  bash "$REPO_ROOT/scripts/package-backend.sh"
fi
[[ -d "$REPO_ROOT/backend/.build/attendance" ]] || { echo "ERROR: backend not packaged" >&2; exit 1; }

cd "$REPO_ROOT/infra"
sam deploy \
  --config-file samconfig.toml \
  --resolve-s3 \
  "${AWS_PROFILE_ARGS[@]}" \
  --region "$AWS_REGION" \
  --stack-name "$(app_stack_name)" \
  --no-progressbar \
  --parameter-overrides \
    "ProjectName=$PROJECT_NAME" \
    "OfficeTz=$OFFICE_TZ" \
    "ReservedConcurrency=${RESERVED_CONCURRENCY:-0}"
