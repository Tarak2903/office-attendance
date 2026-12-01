#!/usr/bin/env bash
# Builds backend/.build: our code + runtime deps as Lambda python3.13 / arm64 wheels.
# Works on any OS (no Docker, no matching local Python needed) because pip downloads
# the Linux aarch64 wheels explicitly. Used both locally and in GitHub Actions.
source "$(dirname "$0")/lib.sh"

OUT="$REPO_ROOT/backend/.build"
PY="$(pick_python)"
rm -rf "$OUT"
mkdir -p "$OUT"

"$PY" -m pip install --quiet --disable-pip-version-check \
  --requirement "$REPO_ROOT/backend/src/requirements.txt" \
  --target "$OUT" \
  --implementation cp --python-version 3.13 --abi cp313 --abi abi3 --abi none \
  --platform manylinux_2_34_aarch64 --platform manylinux_2_28_aarch64 \
  --platform manylinux2014_aarch64 --platform any \
  --only-binary=:all: --upgrade

cp -r "$REPO_ROOT/backend/src/attendance" "$OUT/"
find "$OUT" -type d \( -name '__pycache__' -o -name '*.dist-info' \) -prune -exec rm -rf {} +
echo "Packaged backend into backend/.build ($(du -sh "$OUT" | cut -f1))"
