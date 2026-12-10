#!/usr/bin/env bash
set -euo pipefail
# Run on a clean CI checkout only. Do not use this on a production host.
test ! -e .env
cp .env.example .env
trap 'docker compose -p tsu-smoke down -v --remove-orphans; rm -f .env' EXIT
python3 - <<'PY'
from pathlib import Path
import secrets
p=Path(".env")
p.write_text(p.read_text().replace("APP_SECRET=\n","APP_SECRET="+secrets.token_hex(32)+"\n"))
p.chmod(0o600)
PY
docker compose -p tsu-smoke config -q
docker compose -p tsu-smoke up -d --build --wait catalogue worker
curl --fail --silent http://127.0.0.1:8091/health
test "$(curl --silent --output /dev/null --write-out '%{http_code}' http://127.0.0.1:8091/api/stories)" = "401"
docker compose -p tsu-smoke exec -T catalogue python preflight.py
docker compose -p tsu-smoke exec -T catalogue python -c 'from store import connect; c=connect("/data/store.db"); assert c.execute("SELECT COUNT(*) FROM stories").fetchone()[0]>=110'
docker compose -p tsu-smoke restart catalogue
docker compose -p tsu-smoke up -d --wait catalogue
curl --fail --silent http://127.0.0.1:8091/health
