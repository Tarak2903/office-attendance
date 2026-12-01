#!/usr/bin/env bash
# Build the Angular app against the deployed stack and publish it to the S3 website bucket.
# Same script locally and in GitHub Actions. Usage: scripts/deploy-frontend.sh [--skip-build]
source "$(dirname "$0")/lib.sh"
load_env PROJECT_NAME AWS_REGION OFFICE_TZ

STACK="$(app_stack_name)"
BUCKET="$(stack_output "$STACK" FrontendBucket)"
API="$(stack_output "$STACK" ApiUrl)"
SITE="$(stack_output "$STACK" FrontendUrl)"
FE="$REPO_ROOT/frontend"
DIST="$FE/dist/frontend/browser"

bash "$REPO_ROOT/scripts/write-frontend-config.sh" "$STACK" "$FE/public/config.json"

if [[ "${1:-}" != "--skip-build" ]]; then
  (cd "$FE" && npx ng build --configuration production)
fi
cp "$FE/public/config.json" "$DIST/config.json"

# S3 websites can't send response headers, so the Content-Security-Policy goes in a <meta> tag.
API_ORIGIN="$(echo "$API" | sed -E 's#^(https://[^/]+).*#\1#')"
CSP="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://cognito-idp.${AWS_REGION}.amazonaws.com ${API_ORIGIN}; object-src 'none'; base-uri 'self'; form-action 'self'"
"$(pick_python)" - "$DIST/index.html" "$CSP" <<'PY'
import sys
path, csp = sys.argv[1], sys.argv[2]
html = open(path, encoding="utf-8").read()
marker = "<!-- CSP: injected at deploy"
tag = f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
if marker not in html:
    sys.exit("CSP marker missing from index.html")
start = html.index(marker)
end = html.index("-->", start) + 3
open(path, "w", encoding="utf-8", newline="\n").write(html[:start] + tag + html[end:])
PY

AWSARGS=("${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION")
# Hashed bundles: cache for a year. index.html and config.json: always revalidate.
aws s3 sync "$DIST" "s3://$BUCKET" "${AWSARGS[@]}" --delete --only-show-errors \
  --exclude index.html --exclude config.json \
  --cache-control "public,max-age=31536000,immutable"
for f in index.html config.json; do
  aws s3 cp "$DIST/$f" "s3://$BUCKET/$f" "${AWSARGS[@]}" --only-show-errors \
    --cache-control "no-cache,no-store,must-revalidate"
done
echo "Frontend published: $SITE"
