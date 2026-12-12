# Oracle ARM64 staging runbook

**Production is on hold.** This procedure is for a new disposable staging VM, bot, channels, site and database. The files in this PR prepare a rehearsal. They do not start a server, switch bots or collect money.

**உரிமையாளருக்கான குறிப்பு** — நிரந்தர ஒலி, காணொளிக் கோப்புகள் தனிப்பட்ட Telegram சேனலிலேயே இருக்கும். சோதனைக்குத் தனி bot, தனி சேனல்கள், தனி Oracle VM தேவை. உண்மையான வாடிக்கையாளர் தரவு அல்லது பணத்தைப் பயன்படுத்த வேண்டாம். பணம் பெறும் வசதிகளை முடக்கியே வைத்திருக்கவும்.

## 1. Provision a clean host

- Use a separate Oracle Ampere A1 instance running a supported 64-bit Ubuntu LTS image. Budget 4 cores and 24 GiB of RAM for this example. Allow at least 40 GiB free for the native C++ build and Docker images. The three media-related tmpfs ceilings alone sum to 11.75 GiB. Leave headroom for the OS, FFmpeg, the daemon, workers and page cache. Disable swap or encrypt it. Keep crash dumps and memory snapshots private. A smaller VM needs smaller ceilings and a lower file limit.
- Use a separate subnet/security list, deployment account, encrypted boot disk and encrypted backup block volume. Restrict SSH to administrators and open only TCP 80 and 443 to the reverse proxy for certificate validation and HTTPS. Limit testers at the edge where feasible. Never publish 8081, 8091, 18091, database files or Docker's socket. Allow outbound Telegram, DNS, time sync, certificate issuance and trusted package sources. Review both OCI and host firewall rules.
- Follow the [Docker Engine Ubuntu installation guide](https://docs.docker.com/engine/install/ubuntu/) for ARM64 including BuildKit and Compose v2. Install Git and [Caddy 2](https://caddyserver.com/docs/install#debian-ubuntu-raspbian). Keep this host out of production update timers and self-hosted runner groups. Docker administrators can see container credentials.
- Use a clean checkout of the reviewed PR head from `sathiyamoorthy-max/tamil-story-universe`. Verify the exact SHA in PR #2 before running any build. Do not run `run_all.sh`, `enable_updates.sh` or `update_all.sh` on this VM. Leave other installations and bots alone.

```bash
test "$(uname -m)" = aarch64
docker compose version
git branch --show-current
git rev-parse HEAD
git status --short
df -h /var/lib/docker
free -h
bash tests/stage_config.sh
umask 077
test ! -e .env.staging && install -m 600 .env.staging.example .env.staging
```

## 2. Configure only test identities

Edit the private `.env.staging` with an editor that leaves no shared backups. Use an independent random secret of at least 32 bytes for `STAGE_APP_SECRET`. Keep staging variables out of the shell environment because exported values can override Compose files. Never print a resolved Compose configuration, signed login data or bot request paths.

| Field | Value |
|---|---|
| STAGE_BOT_TOKEN | Newly created BotFather test bot token. Use no existing poller or webhook. |
| STAGE_API_ID and STAGE_API_HASH | Dedicated Telegram application credentials from [my.telegram.org](https://core.telegram.org/api/obtaining_api_id). Only the official daemon receives them. |
| STAGE_OWNER_ID and STAGE_REVIEWER_ID | Different numeric Telegram users. Each person starts the test bot privately. |
| STAGE_VAULT_ID | A new private common archive channel ID beginning with `-100`. Give the test bot posting rights. Create a second private channel for the test series. No delete privilege is needed. |
| STAGE_MINIAPP_URL and STAGE_WEBSITE_HOST | Initially empty for chat-only checks. Later use the Mini App HTTPS URL and the separate website hostname without scheme. |
| STAGE_OWNER_ALERTS | Initially false. Set true only for an agreed test delivery to the test owner. |
| STAGE_PAYEE_VPA and STAGE_PAYEE_NAME | Initially empty. For a format-only check use a synthetic handle and label. Keep the actual receiving account in an approved secret store. |

Use the standalone Compose file. It sets a separate project name, forbids payment and automatic marketing switches, and passes only selected variables. The shell function below targets this project for every command in the rest of the guide.

```bash
tsu_stage() {
  docker compose --env-file .env.staging -p tsu-arm64-stage -f compose.staging.yaml --profile poll "$@"
}
tsu_stage config --quiet
tsu_stage build telegram-bot-api catalogue worker bot
tsu_stage run --rm --no-deps telegram-bot-api --help 2>&1 | grep -E -- '--(local|files-dir|temp-dir)'
```

The [pinned official 10.5 source](https://github.com/tdlib/telegram-bot-api/tree/5df614c91dab8662cfbb24a501ec89949fdcfebb) builds natively with its TDLib submodule. Verify the revision and all three options before proceeding. Its [local mode](https://github.com/tdlib/telegram-bot-api/blob/5df614c91dab8662cfbb24a501ec89949fdcfebb/README.md#usage) returns an absolute file path from getFile, lifts the cloud download restriction and documents uploads up to 2,000 MB. The application independently caps accepted data at `LOCAL_BOT_MAX_MB × 1,048,576` bytes. Staging sets 2000. Cloud mode retains a 20 MiB ceiling. The application ceiling cannot extend Telegram's upload or account limits.

## 3. Local Bot API and storage

Only use the new staging bot. If someone has already used its cloud session, stop the staging poller first, check for pending updates and follow Telegram's [logOut procedure](https://core.telegram.org/bots/api#logout) before moving that staging bot to local mode. Cloud return has a ten-minute delay after logout. A pre-existing webhook needs a reviewed change on that bot before polling. Never log out or redirect a production bot. Do not send tokens through command-line URLs.

```bash
tsu_stage up -d --wait telegram-bot-api catalogue worker
tsu_stage exec -T catalogue python preflight.py
tsu_stage exec -T catalogue df -h /data /playback /tg-files /tmp
tsu_stage exec -T telegram-bot-api df -h /tg-state /tg-files /tmp
tsu_stage exec -T catalogue python - <<'PY'
import os, media_cache, telegram_vault
assert os.statvfs('/tg-files').f_flag & os.ST_RDONLY
assert len({os.stat(p).st_dev for p in ('/data','/playback','/tg-files')}) == 3
media_cache.configured().clean()
try:
    me = telegram_vault.api('getMe')
    assert me['is_bot'] and str(me['id']) == os.environ['TELEGRAM_BOT_TOKEN'].split(':')[0]
except Exception:
    raise SystemExit('Local staging bot identity check failed') from None
print('Local bot identity and isolated mounts verified')
PY
tsu_stage up -d --wait bot
tsu_stage ps
tsu_stage exec -T catalogue python operations.py
```

Expect `media_cache_ready`, `telegram_only_storage` and `storage_policy_consistent` to be true. Verify payments and website checkout are false. The worker takes an initial daily snapshot. Recheck operations after its first successful tick. Stop on missing quotas, writable Telegram mounts, an unexpected bot identity, stale backup, integrity failure or storage alarm.

| Filesystem | Policy |
|---|---|
| Private Telegram channels | Permanent authorized originals. Preserve channel ownership, bot membership and access to earlier archives. Hiding an episode or evicting a cache entry never calls Telegram delete. |
| /data and /tg-state | Separate private named volumes for SQLite, daily snapshots and daemon authorization/state. Do not expose daemon state to the app. No bulk catalogue export or Studio publisher in this profile. |
| /tg-files | 6,144 MiB shared tmpfs for official daemon downloads. Only the daemon writes. The app consumes approved media paths read-only. |
| /playback | 3,584 MiB shared tmpfs. Application payload budget 3,072 MiB, 128 entries including reservations, 512 MiB free floor, one hour idle lifetime. |
| /tmp | Daemon HTTP temporary files limited to 2,304 MiB. Each app service gets 128 MiB. Telegram intake uses file IDs and mounted paths. |

The daemon manages its own files. Its tmpfs can fill independently of the application cache. Check free space before another large transfer. If the daemon cannot reclaim enough space, pause intake, drain streams and copies, confirm there are no unconfirmed deliveries, then stop the entire staging project with `tsu_stage stop`. Confirm all consumers of the tmpfs volumes have stopped and the temporary mounts have been released. Start the project again with `tsu_stage up -d --wait`, recheck sizes and retrieve a known original. Keep the state and database volumes. Never delete Telegram messages, edit TDLib files or run volume-pruning commands to reclaim media space. Loss of an ephemeral file may require a new getFile call.

## 4. Database recovery rehearsal

Daily online SQLite snapshots rotate locally over 14 days. Also mount a separate encrypted block filesystem at `/mnt/tsu-stage-backup`, accessible only by the operator and the container UID 10001. Check the mount before writing. This procedure leaves channel references in the database and excludes audio and video bytes. Keep application credentials separately recoverable. Backups contain customer and payment metadata when used with real data. Apply restricted retention, off-host encrypted copies and regular restore drills.

```bash
mountpoint -q /mnt/tsu-stage-backup || exit 1
sudo install -d -m 700 -o 10001 /mnt/tsu-stage-backup/snapshots
tsu_stage run --rm --no-deps -v /mnt/tsu-stage-backup/snapshots:/private \
  -e PRIVATE_BACKUP_DIR=/private worker python private_backup.py
# Replace the placeholder with just the new directory name printed above.
snapshot=snapshot-REPLACE
tsu_stage run --rm --no-deps -v /mnt/tsu-stage-backup/snapshots:/private:ro \
  worker python backup_restore.py "/private/$snapshot" --restore-to /tmp/verified-restore
```

For a database approaching 128 MiB, bind a separate empty encrypted scratch directory at `/restore` and restore to a new child there. Require matching counts, SHA-256, integrity and foreign keys. Check the original bot can still retrieve both audio and video. A database alone cannot restore a deleted channel or lost Telegram media. Keep legally required master copies separately with the rights holder.

## 5. HTTPS and Mini App activation

1. Point two staging DNS records to this VM. Copy [Caddyfile.staging](Caddyfile.staging) to an isolated Caddy configuration and replace both reserved hostnames. Use Caddy's automatic certificates. Allow large response waits for cold getFile and byte ranges. Disable access logging of auth data, UTR headers, URLs and bodies. Apply edge request limits for signed login and uploads. Validate before enabling the new virtual hosts.
2. Use `sudo caddy validate --config /etc/caddy/Caddyfile` followed by `sudo systemctl reload caddy` on the dedicated VM. Verify certificate names and renewal. Set `STAGE_MINIAPP_URL=https://mini-stage.YOURDOMAIN/` and `STAGE_WEBSITE_HOST=web-stage.YOURDOMAIN` with the actual hosts. Apply with `tsu_stage up -d --wait`. Check `python preflight.py` inside catalogue again. Confirm both HTTPS and host separation checks.
3. Request `/health` on the Mini App host, expect 200. Expect 401 from an anonymous `/api/stories` and 404 from website `/login` and Mini App `/web/browse`. Verify the proxy rejects unexpected hosts. No public endpoint should serve the Bot API, cache directories or SQLite.
4. In BotFather select only the test bot. Configure its Main Mini App and menu button for the staging HTTPS URL. Open from Telegram on Android and iOS, check signed login, Tamil text, owner-only controls and customer denial. Ordinary browser visits cannot create a signed Telegram session. Confirm there is just one poller.

## 6. Live staging acceptance, no payment

- Record rights and license a synthetic test series. Assign its dedicated private staging channel through owner controls. Verify channel posting permission. Use generated or explicitly authorized AAC M4A and H.264/AAC MP4 files. Send as files to preserve bytes. Use one caption per item such as `Episode 1` on the dedicated route. Do not reuse identical decoded audio across episodes. Exercise owner intake with a separate item. Confirm a protected external source stays held.
- For each format, target 100,000,000, 200,000,000, 500,000,000 and 2,000,000,000 bytes where the account, client and server support them. Record exact sizes, original hashes, ingest time, peak memory, cold start and warm seek times. Use a long real decode as well as size fixtures. Separate upload refusal, getFile failure, codec failure, archive uncertainty and space pressure in results. An unsupported size remains unverified.
- Once the owner sees a stored item, use the actual story ID, type, episode number and source byte count. For example, run `tsu_stage exec -T catalogue python stage_probe.py STORY_ID video 4 2000000000`. It calls getFile for a licensed, visible, indexed archive reference, bypasses the playback cache and compares size and SHA-256. It makes no uploads or Telegram mutations. Run again after expiry and a drained restart.
- Enable an episode preview for test users. Seek to beginning, middle and end with four concurrent clients. Check HTTP 206 and Content-Range, disconnect a client, hide the episode or withdraw preview and check 403/404 on subsequent requests. Confirm one cold fill, subsequent hits, no public paths, retention of an active stream under pressure and reclamation after close. Never log token-bearing requests. Check the owner dashboard and `operations.py` during the test. Test alerts with synthetic limits on the disposable VM, without filling the host disk. Confirm warning and recovery.
- For UPI, follow [MANUAL_UPI.md](MANUAL_UPI.md). The owner verifies the actual receiving name and VPA independently with the bank outside this rehearsal. `upi_payee_valid` checks format alone. Keep both manual switches, Stars, refunds, web checkout, sign-up and reconciliation off. Use `python tests/upi_smoke.py` only in an isolated development checkout with synthetic receipts. Verify separate staff IDs and owner pause. No real QR collection, bank transfer, OTP, proof or refund is part of staging.
- Retain sanitized acceptance records. Stop on incorrect entitlement, secret exposure, duplicate grants, a missing original, filesystem pressure, backup failure, Telegram rate limits or uncertain archive delivery. Pause intake and reconcile through the owner queue. Drain and stop staging before switching versions. Restore only into an isolated new volume and preserve the previous state. Production release and live payments require separate approval after these gates.
