#!/usr/bin/env bash
# One-time: deploy the CI/CD bootstrap stack (GitHub OIDC provider, deploy role, budget).
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION GITHUB_OWNER GITHUB_REPO FRONTEND_GITHUB_REPO BUDGET_LIMIT_USD BUDGET_ALERT_EMAIL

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

# GitHub's OIDC subject prefix (immutable "owner@id/repo@id" form on new repos). Needs `gh auth login`.
sub_prefix() { # sub_prefix <repo>
  local p
  p="$(gh api "repos/$GITHUB_OWNER/$1/actions/oidc/customization/sub" \
    --jq '.sub_claim_prefix // empty' 2>/dev/null || true)"
  echo "${p:-repo:$GITHUB_OWNER/$1}"
}
SUB_PREFIX="$(sub_prefix "$GITHUB_REPO")"
FE_SUB_PREFIX="$(sub_prefix "$FRONTEND_GITHUB_REPO")"
echo "Backend OIDC subject:  $SUB_PREFIX:ref:refs/heads/main"
echo "Frontend OIDC subject: $FE_SUB_PREFIX:ref:refs/heads/main"

aws cloudformation deploy "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
  --stack-name "${PROJECT_NAME}-bootstrap" \
  --template-file "$REPO_ROOT/infra/bootstrap.yaml" \
  --capabilities CAPABILITY_NAMED_IAM \
  --no-fail-on-empty-changeset \
  --parameter-overrides \
    "ProjectName=$PROJECT_NAME" \
    "GitHubSubjectPrefix=$SUB_PREFIX" \
    "FrontendGitHubSubjectPrefix=$FE_SUB_PREFIX" \
    "BudgetLimitUsd=$BUDGET_LIMIT_USD" \
    "BudgetAlertEmail=$BUDGET_ALERT_EMAIL" \
    "ExistingOidcProviderArn=$EXISTING"

aws cloudformation describe-stacks "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
  --stack-name "${PROJECT_NAME}-bootstrap" --query "Stacks[0].Outputs" --output table
