#!/usr/bin/env bash
# Package the Lambda and deploy the SAM app stack. Same script locally and in CodeBuild.
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION OFFICE_TZ

bash "$REPO_ROOT/scripts/package-backend.sh"

# CodeBuild packages into the bootstrap artifacts bucket; locally SAM manages its own bucket.
if [[ -n "${SAM_ARTIFACTS_BUCKET:-}" ]]; then
  S3_ARGS=(--s3-bucket "$SAM_ARTIFACTS_BUCKET" --s3-prefix sam)
else
  S3_ARGS=(--resolve-s3)
fi

cd "$REPO_ROOT/infra"
sam deploy \
  --config-file samconfig.toml \
  "${S3_ARGS[@]}" \
  "${AWS_PROFILE_ARGS[@]}" \
  --region "$AWS_REGION" \
  --stack-name "$(app_stack_name)" \
  --no-progressbar \
  --parameter-overrides \
    "ProjectName=$PROJECT_NAME" \
    "OfficeTz=$OFFICE_TZ" \
    "ReservedConcurrency=${RESERVED_CONCURRENCY:-0}"
