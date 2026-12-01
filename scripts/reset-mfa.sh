#!/usr/bin/env bash
# For a user who lost their phone: remove their authenticator, invalidate their password and sign
# them out everywhere. Prints a one-time temporary password to YOUR terminal - give it to the user
# in person or by phone (not by email/chat). At next login they choose a new password and scan a
# new QR code. Usage: scripts/reset-mfa.sh <username>
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION

[[ $# -eq 1 ]] || { echo "Usage: $0 <username>" >&2; exit 2; }
USERNAME="$1"
POOL_ID="$(stack_output "$(app_stack_name)" UserPoolId)"
COMMON=("${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" --user-pool-id "$POOL_ID" --username "$USERNAME")

aws cognito-idp admin-get-user "${COMMON[@]}" --query Username --output text >/dev/null

# 1) Remove the registered authenticator.
if aws cognito-idp admin-delete-software-token help >/dev/null 2>&1; then
  aws cognito-idp admin-delete-software-token "${COMMON[@]}"
  echo "Removed the authenticator registered for '$USERNAME'."
else
  # Older AWS CLI: turn TOTP off for the user; with pool MFA = ON they must enrol again.
  aws cognito-idp admin-set-user-mfa-preference "${COMMON[@]}" \
    --software-token-mfa-settings Enabled=false,PreferredMfa=false
  echo "Disabled the authenticator for '$USERNAME' (update the AWS CLI for a full removal)."
fi

# 2) Invalidate the old password: whoever re-enrols must hold this fresh one-time password.
TEMP_PW="$("$(pick_python)" -c "import secrets,string;a=string.ascii_letters+string.digits;print('Tmp-'+''.join(secrets.choice(a) for _ in range(14))+'#9',end='')")"
aws cognito-idp admin-set-user-password "${COMMON[@]}" --password "$TEMP_PW" --no-permanent

# 3) Kill every existing session/refresh token.
aws cognito-idp admin-user-global-sign-out "${COMMON[@]}"

echo "Signed '$USERNAME' out of all devices."
echo
echo "  One-time password for '$USERNAME':  $TEMP_PW"
echo
echo "Give it to them in person or by phone. At login they set a new password, then scan a new QR code."
