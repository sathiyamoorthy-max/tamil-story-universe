#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
export GIT_TERMINAL_PROMPT=0
exec 9>"$HOME/.tsu-update.lock"
flock -n 9 || { echo "Another update is running."; exit 0; }
[[ "$(git branch --show-current)" == main ]] || { echo "Expected main branch; refusing update."; exit 1; }
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || { echo "Tracked local edits; refusing update."; exit 1; }
git fetch origin main
target="$(git rev-parse origin/main)"
if [ -f .last-deployed ] && [ "$(cat .last-deployed)" = "$target" ] && [ "$(git rev-parse HEAD)" = "$target" ]; then
  echo "Already current: $target"
  curl -fsS --max-time 5 http://127.0.0.1:8091/health >/dev/null
  if grep -Eq '^TELEGRAM_BOT_TOKEN=.+
fi
git merge --ff-only "$target"
[[ "$(git rev-parse HEAD)" == "$target" ]] || { echo "HEAD differs from origin/main"; exit 1; }
# Use an isolated Python environment even when systemd runs without shell activation.
venv="$HOME/.tsu-venv"
test -x "$venv/bin/python" || python3 -m venv "$venv"
export PATH="$venv/bin:$PATH"
python -m pip install --disable-pip-version-check -r requirements.txt
bash -n run_all.sh
bash -n update_all.sh
bash -n enable_updates.sh
python -m compileall -q .
# run_all executes tests before replacing any services.
bash run_all.sh
curl -fsS --retry 3 --retry-delay 2 http://127.0.0.1:8091/health >/dev/null
printf "%s\n" "$target" > .last-deployed.tmp
mv .last-deployed.tmp .last-deployed
echo "Deployed: $target"
 .env; then
    docker compose --profile telegram exec -T bot python bot_heartbeat.py
  fi
  exit 0
fi
git merge --ff-only "$target"
[[ "$(git rev-parse HEAD)" == "$target" ]] || { echo "HEAD differs from origin/main"; exit 1; }
# Use an isolated Python environment even when systemd runs without shell activation.
venv="$HOME/.tsu-venv"
test -x "$venv/bin/python" || python3 -m venv "$venv"
export PATH="$venv/bin:$PATH"
python -m pip install --disable-pip-version-check -r requirements.txt
bash -n run_all.sh
bash -n update_all.sh
bash -n enable_updates.sh
python -m compileall -q .
# run_all executes tests before replacing any services.
bash run_all.sh
curl -fsS --retry 3 --retry-delay 2 http://127.0.0.1:8091/health >/dev/null
printf "%s\n" "$target" > .last-deployed.tmp
mv .last-deployed.tmp .last-deployed
echo "Deployed: $target"
