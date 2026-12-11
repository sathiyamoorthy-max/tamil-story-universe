#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "=== Tamil Story Universe ==="
echo "Git checkout: $(git rev-parse --short HEAD)"
echo "Last deployed: $(cat .last-deployed 2>/dev/null || echo 'not recorded')"
echo "=== Containers ==="
docker compose --profile telegram ps --all
echo "=== Catalogue ==="
curl -fsS --max-time 5 http://127.0.0.1:8091/health || echo "Catalogue health failed"
echo
echo "=== Bot polling ==="
docker compose --profile telegram exec -T bot python bot_heartbeat.py || echo "Polling health unconfirmed"
echo "=== Update timer ==="
systemctl --user list-timers --all --no-pager tamil-story-update.timer || true
echo "=== Storage ==="
df -h .
echo "=== No credentials printed ==="
