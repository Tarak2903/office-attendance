#!/usr/bin/env bash
# Create an employee account. Cognito emails them a temporary password (free, built-in email).
# Usage: scripts/create-user.sh <username> <email> [--admin]
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION

if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <username> <email> [--admin]" >&2
  exit 2
fi
USERNAME="$1"; EMAIL="$2"; MAKE_ADMIN="${3:-}"
if [[ ! "$EMAIL" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]]; then
  echo "ERROR: '$EMAIL' does not look like an email address." >&2
  exit 2
fi

POOL_ID="$(stack_output "$(app_stack_name)" UserPoolId)"
[[ -n "$POOL_ID" && "$POOL_ID" != "None" ]] || { echo "ERROR: app stack not deployed yet." >&2; exit 1; }

if aws cognito-idp admin-get-user "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
     --user-pool-id "$POOL_ID" --username "$USERNAME" >/dev/null 2>&1; then
  echo "User '$USERNAME' already exists - not re-creating."
else
  aws cognito-idp admin-create-user "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
    --user-pool-id "$POOL_ID" \
    --username "$USERNAME" \
    --user-attributes Name=email,Value="$EMAIL" Name=email_verified,Value=true \
    --desired-delivery-mediums EMAIL \
    --query 'User.{username:Username,status:UserStatus}' --output table
  echo "Invite with a temporary password emailed to $EMAIL (check spam)."
fi

if [[ "$MAKE_ADMIN" == "--admin" ]]; then
  aws cognito-idp admin-add-user-to-group "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
    --user-pool-id "$POOL_ID" --username "$USERNAME" --group-name admins
  echo "Added '$USERNAME' to the admins group."
fi
