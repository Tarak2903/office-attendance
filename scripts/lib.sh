#!/usr/bin/env bash
# Shared helpers: load project.env and pick a Python interpreter.
set -euo pipefail
# Git Bash on Windows rewrites args like /proj/param into C:/Program Files/Git/...; stop that.
export MSYS_NO_PATHCONV=1

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && (pwd -W 2>/dev/null || pwd))"

load_env() {
  # In CodeBuild the values arrive as environment variables; locally they come from project.env.
  if [[ -f "$REPO_ROOT/project.env" ]]; then
    set -a
    # shellcheck disable=SC1091
    source <(sed -e 's/[[:space:]]*#.*$//' -e '/^[[:space:]]*$/d' "$REPO_ROOT/project.env")
    set +a
  fi
  local missing=0
  for var in "$@"; do
    if [[ -z "${!var:-}" ]]; then
      echo "ERROR: $var is not set. Fill in the line '$var=' in project.env." >&2
      missing=1
    fi
  done
  [[ $missing -eq 0 ]] || exit 1
  # Only pass --profile when a profile is configured (CodeBuild uses its role instead).
  AWS_PROFILE_ARGS=()
  if [[ -n "${AWS_PROFILE:-}" && -z "${CODEBUILD_BUILD_ID:-}" ]]; then
    AWS_PROFILE_ARGS=(--profile "$AWS_PROFILE")
  fi
  export AWS_REGION AWS_DEFAULT_REGION="${AWS_REGION:-}"
}

pick_python() {
  if command -v python3 >/dev/null 2>&1 && python3 -c 'import sys' >/dev/null 2>&1; then
    echo python3
  else
    echo python
  fi
}

app_stack_name() { echo "${PROJECT_NAME}-app"; }

stack_output() { # stack_output <stack> <OutputKey>
  aws cloudformation describe-stacks "${AWS_PROFILE_ARGS[@]}" --region "$AWS_REGION" \
    --stack-name "$1" --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}
