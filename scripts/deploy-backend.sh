#!/usr/bin/env bash
# Package the Lambda and deploy the SAM app stack. Same script locally and in CodeBuild.
# The origin secret is read from SSM (/<project>/origin-verify-secret) and passed as a NoEcho
# parameter, so it never lands in git or samconfig.toml.
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION OFFICE_TZ

SECRET_PARAM="/${PROJECT_NAME}/origin-verify-secret"
SECRET="$(aws ssm get-parameter "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
  --name "$SECRET_PARAM" --with-decryption --query Parameter.Value --output text 2>/dev/null || true)"
if [[ -z "$SECRET" || "$SECRET" == "None" ]]; then
  echo "ERROR: SSM parameter $SECRET_PARAM not found. Create it once (see docs/RUNBOOK.md)." >&2
  exit 1
fi

bash "$REPO_ROOT/scripts/package-backend.sh"

cd "$REPO_ROOT/infra"
sam deploy \
  --config-file samconfig.toml \
  "${AWS_PROFILE_ARGS[@]}" \
  --region "$AWS_REGION" \
  --stack-name "$(app_stack_name)" \
  --no-progressbar \
  --parameter-overrides \
    "ProjectName=$PROJECT_NAME" \
    "OfficeTz=$OFFICE_TZ" \
    "OriginVerifySecret=$SECRET"
