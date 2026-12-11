#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
command -v docker >/dev/null || { echo "Install Docker Engine and Compose first"; exit 1; }
docker compose version >/dev/null
if [ ! -f .env ]; then cp .env.example .env; fi
python3 - <<'PY'
from pathlib import Path
import secrets
p=Path(".env")
s=p.read_text()
lines=s.splitlines()
if not any(x.startswith("APP_SECRET=") and len(x.split("=",1)[1].strip())>=32 for x in lines):
    lines=[x for x in lines if not x.startswith("APP_SECRET=")]
    lines.append("APP_SECRET="+secrets.token_hex(32))
    p.write_text("\n".join(lines)+"\n")
p.chmod(0o600)
PY
python3 -m unittest -v
docker compose up -d --build --wait catalogue worker
if grep -Eq '^TELEGRAM_BOT_TOKEN=.+
  docker compose --profile telegram up -d --build --wait bot
else
  echo "Bot disabled: set Telegram token first."
fi
if grep -qx 'STUDIO_ENABLED=true' .env; then
  workers="$(sed -n 's/^STUDIO_WORKERS=\([1-4]\)$/\1/p' .env | tail -n 1)"
  docker compose --profile studio up -d --build --wait --scale "studio=${workers:-1}" studio
else
  echo "Original story studio disabled until model endpoints configured."
fi
docker compose ps
 .env; then
  docker compose --profile telegram up -d --build --wait bot
else
  echo "Bot disabled: set Telegram token and public HTTPS Mini App URL first."
fi
if grep -qx 'STUDIO_ENABLED=true' .env; then
  workers="$(sed -n 's/^STUDIO_WORKERS=\([1-4]\)$/\1/p' .env | tail -n 1)"
  docker compose --profile studio up -d --build --wait --scale "studio=${workers:-1}" studio
else
  echo "Original story studio disabled until model endpoints configured."
fi
docker compose ps
