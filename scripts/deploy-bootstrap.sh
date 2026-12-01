#!/usr/bin/env bash
# One-time: deploy the CI/CD bootstrap stack (OIDC provider, roles, CodeBuild, budget).
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION GITHUB_OWNER GITHUB_REPO BUDGET_LIMIT_USD BUDGET_ALERT_EMAIL OFFICE_TZ

EXISTING="$(aws iam list-open-id-connect-providers "${AWS_PROFILE_ARGS[@]}" \
  --query "OpenIDConnectProviderList[?ends_with(Arn, 'token.actions.githubusercontent.com')].Arn | [0]" \
  --output text)"
[[ "$EXISTING" == "None" ]] && EXISTING=""
# If this stack created the provider earlier, keep managing it here.
if [[ -n "$EXISTING" ]] && aws cloudformation describe-stack-resource "${AWS_PROFILE_ARGS[@]}" \
     --region "$AWS_REGION" --stack-name "${PROJECT_NAME}-bootstrap" \
     --logical-resource-id GitHubOidcProvider >/dev/null 2>&1; then
  EXISTING=""
fi

aws cloudformation deploy "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
  --stack-name "${PROJECT_NAME}-bootstrap" \
  --template-file "$REPO_ROOT/infra/bootstrap.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --no-fail-on-empty-changeset \
  --parameter-overrides \
    "ProjectName=$PROJECT_NAME" \
    "GitHubOwner=$GITHUB_OWNER" \
    "GitHubRepo=$GITHUB_REPO" \
    "OfficeTz=$OFFICE_TZ" \
    "BudgetLimitUsd=$BUDGET_LIMIT_USD" \
    "BudgetAlertEmail=$BUDGET_ALERT_EMAIL" \
    "ExistingOidcProviderArn=$EXISTING"

aws cloudformation describe-stacks "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
  --stack-name "${PROJECT_NAME}-bootstrap" --query "Stacks[0].Outputs" --output table
