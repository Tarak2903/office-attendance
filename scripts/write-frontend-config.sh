#!/usr/bin/env bash
# Write the Angular runtime config from the app stack's outputs.
# Usage: scripts/write-frontend-config.sh [stack-name] [out-path]
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION OFFICE_TZ

STACK="${1:-$(app_stack_name)}"
OUT="${2:-$REPO_ROOT/frontend/public/config.json}"
POOL="$(stack_output "$STACK" UserPoolId)"
CLIENT="$(stack_output "$STACK" UserPoolClientId)"
API="$(stack_output "$STACK" ApiUrl)"
[[ -n "$POOL" && "$POOL" != "None" && -n "$API" ]] || { echo "ERROR: no outputs on stack $STACK" >&2; exit 1; }

mkdir -p "$(dirname "$OUT")"
cat > "$OUT" <<JSON
{
  "region": "$AWS_REGION",
  "userPoolId": "$POOL",
  "userPoolClientId": "$CLIENT",
  "apiUrl": "$API",
  "appName": "${APP_DISPLAY_NAME:-Office Attendance}",
  "officeTz": "$OFFICE_TZ"
}
JSON
echo "Wrote $OUT"
