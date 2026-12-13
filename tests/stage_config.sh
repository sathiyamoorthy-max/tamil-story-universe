#!/usr/bin/env bash
# Validate an isolated render without reading real bot credentials or starting services.
set -eu -o pipefail
cd "$(dirname "$0")/.."
python3 - <<'CHECK'
import json, subprocess
import staging
for tier in staging.TIERS:
    limits = staging.budget(tier)
    env = {**staging.HOST, **{k:str(v) for k,v in limits.items()},
           "STAGE_APP_SECRET":"fixture","STAGE_BOT_TOKEN":"fixture","STAGE_API_ID":"10",
           "STAGE_API_HASH":"fixture","STAGE_OWNER_ID":"11","STAGE_VAULT_ID":"-1001",
           "STAGE_TEST_BOT":"fixturebot","STAGE_DB_SLOT":"x","STAGE_APP_IMAGE":"tsu-test:local",
           "STAGE_API_IMAGE":"tsu-test:api"}
    data=json.loads(subprocess.check_output(["docker","compose","--env-file","/dev/null","-p","tsu-lite-test",
          "-f","compose.staging.yaml","--profile","poll","config","--format","json"],env=env))
    assert data["volumes"]["stage-data"]["external"]
    assert data["volumes"]["stage-data"]["name"]=="tsu-lite-test-data-x"
    assert sum(float(v["cpus"]) for v in data["services"].values())<=1.0
    assert sum(int(v["mem_limit"]) for v in data["services"].values())==staging.ram_cap(tier)*1048576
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
        assert env["TELEGRAM_ONLY_STORAGE"]=="true" and env["LOCAL_BOT_MAX_MB"]==str(tier)
        for flag in ("LIVE_PAYMENTS_ENABLED","STARS_REFUNDS_ENABLED","MANUAL_UPI_ENABLED","MANUAL_UPI_TESTED",
                     "WEB_CHECKOUT_ENABLED","PRIVATE_BACKUP_REMOTE_ENABLED","AUTHORIZED_SOURCE_ENABLED",
                     "UPSTREAM_WATCH_ENABLED","DEALER_SYNC_ENABLED"):
            assert env[flag]=="false",flag
    for name in ("stage-files","stage-playback"):
        opts=data["volumes"][name]["driver_opts"]
        assert opts["type"]=="tmpfs" and "size=" in opts["o"] and "mode=0700" in opts["o"]
    for service in services.values():
        assert "build" not in service and service["pull_policy"]=="never"
        assert service["restart"]=="no" and service["memswap_limit"]==service["mem_limit"]
        assert int(service["pids_limit"])<=96
    assert "size="+str(limits["STAGE_FILES_MIB"])+"m," in data["volumes"]["stage-files"]["driver_opts"]["o"]
    assert "size="+str(limits["STAGE_PLAYBACK_MIB"])+"m," in data["volumes"]["stage-playback"]["driver_opts"]["o"]
    print("Validated ARM64 staging profile",tier,"MiB")
CHECK
