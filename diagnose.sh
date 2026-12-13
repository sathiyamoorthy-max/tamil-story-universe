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
docker compose exec -T worker python -c "from bot_heartbeat import healthy; raise SystemExit(0 if healthy(max_age=1800,service='worker') else 1)" || echo "Worker heartbeat unconfirmed"
echo "=== Event-driven GitHub runner ==="
systemctl list-units --type=service --all --no-pager "actions.runner.*" || true
echo "=== Legacy timers (should be disabled) ==="
systemctl --user is-enabled tamil-story-update.timer 2>/dev/null || true
systemctl is-enabled tsu-oracle-update.timer 2>/dev/null || true
echo "=== Storage ==="
df -h .
echo "=== No credentials printed ==="
docker compose exec -T worker python operations.py || echo "Check disk, backups, queue and database health"
