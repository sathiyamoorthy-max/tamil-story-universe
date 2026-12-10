#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
git fetch origin main
if [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ]; then
  echo "Already current."
  exit 0
fi
git merge --ff-only origin/main
bash run_all.sh
