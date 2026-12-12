#!/usr/bin/env bash
# Disposable CI-only fixture, isolated from all live bots and the network.
set -euo pipefail
cd "$(dirname "$0")/.."
image=${1:?supply a local application test image}
docker image inspect "$image" >/dev/null
prefix="tsu-fixture-$(python3 -c 'import secrets; print(secrets.token_hex(10))')"
scratch=$(mktemp -d)
volumes=()
cleanup_fixture() {
    if (("${#volumes[@]}")); then docker volume rm "${volumes[@]}" >/dev/null; fi
    rm -f "$scratch/snapshot.db" "$scratch/nginx.conf"
    rmdir "$scratch"
}
trap cleanup_fixture EXIT
fixture_volume() {
    local name="$prefix-$1"
    shift
    if docker volume inspect "$name" >/dev/null 2>&1; then exit 1; fi
    docker volume create "$@" "$name" >/dev/null
    volumes+=("$name")
}
fixture_volume data
fixture_volume restored
fixture_volume files --opt type=tmpfs --opt device=tmpfs --opt o=size=768m,uid=10001,mode=0700,nosuid,nodev,noexec
fixture_volume playback --opt type=tmpfs --opt device=tmpfs --opt o=size=320m,uid=10001,mode=0700,nosuid,nodev,noexec
base=(docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges --tmpfs /tmp:size=32m,nosuid,nodev,noexec,mode=1777)
"${base[@]}" -v "$prefix-data:/data" -v "$prefix-files:/tg-files:ro" -v "$prefix-playback:/playback" \
  -e APP_SECRET=00000000000000000000000000000000 -e OWNER_TELEGRAM_ID=11 \
  -e MEDIA_CACHE_DIR=/playback -e MEDIA_CACHE_MAX_MB=256 -e MEDIA_MIN_FREE_MB=48 \
  -e LOCAL_BOT_MEDIA_ROOT=/tg-files -e LOCAL_BOT_API_URL=http://telegram-bot-api:8081 \
  -e STAGE_FILES_MIB=768 -e STAGE_PLAYBACK_MIB=320 -e LOCAL_BOT_MAX_MB=200 \
  -e STORY_DB=/data/store.db -e MEDIA_ROOT=/data/media -e TELEGRAM_VAULT_ENABLED=true \
  -e TELEGRAM_ONLY_STORAGE=true -e PYTHONDONTWRITEBYTECODE=1 "$image" python - <<'PY'
import os, hashlib
import app, media_cache, stage_runtime
assert os.getuid() == 10001
stage_runtime.check_mounts()
with app.app.test_client() as client:
    assert client.get("/health").status_code == 200
    assert client.get("/api/stories").status_code == 401
cache=media_cache.configured()
with cache.acquire(hashlib.sha256(b"generated").hexdigest(),lambda: b"generated") as stream:
    assert stream.read()==b"generated"
print("App, storage and authentication verified with no network")
PY
"${base[@]}" -v "$prefix-data:/data" "$image" python -B stage_runtime.py snapshot > "$scratch/snapshot.db"
"${base[@]}" -v "$prefix-restored:/data" "$image" python -B stage_runtime.py restore < "$scratch/snapshot.db"
if "${base[@]}" -v "$prefix-restored:/data" "$image" python -B stage_runtime.py restore < "$scratch/snapshot.db"; then
    echo "Existing database incorrectly overwritten" >&2
    exit 1
fi
echo "Isolated database restored once and overwrite refused"
{
    printf 'pid /tmp/nginx.pid;\nevents {}\nhttp { server { listen 127.0.0.1:18092; server_name stage.example.invalid;\n'
    cat nginx.staging.conf
    printf '\n} }\n'
} > "$scratch/nginx.conf"
docker run --rm -i --network none --entrypoint sh nginx:alpine -ec \
  'cat >/tmp/test-nginx.conf; nginx -t -c /tmp/test-nginx.conf' < "$scratch/nginx.conf"
