#!/usr/bin/env bash
# Validate an isolated render without reading real bot credentials or starting services.
set -eu -o pipefail
cd "$(dirname "$0")/.."
export STAGE_APP_SECRET=fixture STAGE_BOT_TOKEN=fixture STAGE_API_ID=10 STAGE_API_HASH=fixture
export STAGE_OWNER_ID=11 STAGE_REVIEWER_ID=12 STAGE_VAULT_ID=-1001 STAGE_OWNER_ALERTS=false
export STAGE_PAYEE_VPA= STAGE_PAYEE_NAME= STAGE_MINIAPP_URL= STAGE_WEBSITE_HOST=
docker compose --env-file .env.staging.example -p tsu-arm64-stage -f compose.staging.yaml \
  --profile poll config --format json | python3 -c '
import json,sys
data=json.load(sys.stdin)
services=data["services"]
assert set(services)=={"telegram-bot-api","catalogue","worker","bot"}
for name,service in services.items():
    assert service["platform"]=="linux/arm64" and service["read_only"]
    assert service["cap_drop"]==["ALL"]
    if name=="catalogue":
        publish,=service["ports"]
        assert publish["host_ip"]=="127.0.0.1" and str(publish["published"])=="18091"
    else:
        assert not service.get("ports")
    mounts={v["target"]:v for v in service["volumes"]}
    assert mounts["/tg-files"]["source"]=="stage-files"
    env=service["environment"]
    if name=="telegram-bot-api":
        assert "--local" in service["command"] and "--files-dir=/tg-files" in service["command"]
        assert not mounts["/tg-files"].get("read_only")
        assert "TELEGRAM_BOT_TOKEN" not in env
        continue
    assert "TELEGRAM_API_HASH" not in env and mounts["/tg-files"]["read_only"]
    assert mounts["/playback"]["source"]=="stage-playback"
    assert env["TELEGRAM_ONLY_STORAGE"]=="true" and env["LOCAL_BOT_MAX_MB"]=="2000"
    for flag in ("LIVE_PAYMENTS_ENABLED","STARS_REFUNDS_ENABLED","MANUAL_UPI_ENABLED","MANUAL_UPI_TESTED",
                 "WEB_CHECKOUT_ENABLED","PRIVATE_BACKUP_REMOTE_ENABLED","AUTHORIZED_SOURCE_ENABLED"):
        assert env[flag]=="false",flag
for name in ("stage-files","stage-playback"):
    opts=data["volumes"][name]["driver_opts"]
    assert opts["type"]=="tmpfs" and "size=" in opts["o"] and "mode=0700" in opts["o"]
print("Staging configuration validated offline")
'
