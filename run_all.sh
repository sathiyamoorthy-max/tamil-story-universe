#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
command -v docker >/dev/null || { echo "Install Docker Engine and Compose plugin first"; exit 1; }
if [ ! -f .env ]; then
  umask 077
  cp .env.example .env
  echo "Created .env. Live integrations remain disabled."
fi
python3 -m unittest -v
docker compose up -d --build
docker compose ps
