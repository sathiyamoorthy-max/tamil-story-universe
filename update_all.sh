#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
git fetch origin main
if [ -f .last-deployed ] && [ "$(cat .last-deployed)" = "$(git rev-parse origin/main)" ] && [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ]; then
  echo "Already current."
  exit 0
fi
git merge --ff-only origin/main
bash run_all.sh
 git rev-parse HEAD > .last-deployed
