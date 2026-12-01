#!/usr/bin/env bash
# For a user who lost their phone: remove their authenticator and sign them out everywhere.
# At their next login (password still works) Cognito asks them to scan a new QR code.
# Usage: scripts/reset-mfa.sh <username>
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION

[[ $# -eq 1 ]] || { echo "Usage: $0 <username>" >&2; exit 2; }
USERNAME="$1"
POOL_ID="$(stack_output "$(app_stack_name)" UserPoolId)"
COMMON=("${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" --user-pool-id "$POOL_ID" --username "$USERNAME")

aws cognito-idp admin-get-user "${COMMON[@]}" >/dev/null

if aws cognito-idp admin-delete-software-token "${COMMON[@]}" 2>/dev/null; then
  echo "Removed the authenticator registered for '$USERNAME'."
else
  # Older CLIs / APIs: turn TOTP off for the user; with pool MFA = ON they must enrol again.
  aws cognito-idp admin-set-user-mfa-preference "${COMMON[@]}" \
    --software-token-mfa-settings Enabled=false,PreferredMfa=false
  echo "Disabled the authenticator for '$USERNAME'."
fi

aws cognito-idp admin-user-global-sign-out "${COMMON[@]}"
echo "Signed '$USERNAME' out of all devices. They will scan a new QR code at next login."
