# Shared Oracle ARM64 staging

**Use this guide for the existing Ubuntu 24.04 machine.** It supersedes the large-host staging example. Capacity is 2 cores, 11 GiB RAM, no swap and a 45 GB disk with 28 GB reported free. Existing production bots stay up. The installer leaves other checkouts, containers, volumes, databases, SSH settings and NGINX alone. It performs no automatic deployment on push.

## Termux வழியாக ஒரே நிறுவல்

1. Termux Bash-ல் ஏற்கெனவே வேலை செய்யும் SSH முகவரியைப் பயன்படுத்தவும். உதாரணம் `ubuntu@HOST`. Host key-ஐ முன்பே சரிபார்க்கவும். சர்வரில் Docker-ஐ இயக்கும் அனுமதியும் தனிப்பட்ட GitHub repository-ஐ வாசிக்க SSH அனுமதியும் தேவை. பழைய bot token, database அல்லது சேனலைப் பயன்படுத்த வேண்டாம்.
2. [termux_stage.sh](termux_stage.sh) கோப்பின் முழு உள்ளடக்கத்தையும் ஒரே முறை Termux-ல் ஒட்டவும். [PR #2](https://github.com/sathiyamoorthy-max/tamil-story-universe/pull/2) தலைப்பிலுள்ள CI வெற்றிபெற்ற 40 எழுத்து commit SHA-ஐ உள்ளிடவும். ஏற்கெனவே நிறுவிய அடைவு இருந்தால் script அதை மாற்றாது.
3. புதிய சோதனை bot-இன் username, token, உரிமையாளர் ID, விருப்பமான இரண்டாவது சரிபார்ப்பாளர் ID, தனி private channel ID, Telegram API ID/hash ஆகியவற்றை உள்ளிடவும். Token மற்றும் API விவரங்கள் திரையில் காட்டப்படாது. புதிய சோதனை முகவரிகள் தயாராக இல்லாவிட்டால் DNS கேள்விகளை வெறுமையாக விடலாம்.
4. மூன்றாம் தரப்பு aiogram தொகுப்பை ஆய்வு செய்து ஏற்றுக்கொண்டால் மட்டும் `aiogram` என உள்ளிடவும். மாற்றாக வேறு ARM64 இயந்திரத்தில் உருவாக்கிச் சரிபார்த்த உள்ளூர் image ID-ஐ உள்ளிடலாம். இறுதியில் `STAGE` என உள்ளிட்டால் மட்டும் சோதனைச் சேவைகள் தொடங்கும். வேறு எந்தப் பதிலும் நிறுவலைத் தயார்நிலையில் நிறுத்தும்.
5. முதலில் 100 MB, பின்னர் 200 MB பரிசோதிக்கவும். சேமிப்பிடம் மற்றும் பழைய bot-களின் செயல்திறனைப் பார்த்த பிறகே அளவை உயர்த்தவும். பணப் பரிவர்த்தனைகளை இயக்க வேண்டாம்.

## Prerequisites and trust

- Use Termux Bash and OpenSSH with the existing SSH identity. The account on Oracle needs Git, Python 3.11+, local rootful Docker Engine with CPU, PID and memory controllers, Compose v2.24+ and a repository-scoped read-only key for `git@github.com:sathiyamoorthy-max/tamil-story-universe.git`. The procedure disables agent and port forwarding for this connection. Verify the two SSH host keys independently. Never copy a production key or token into this repository.
- Use a **fresh** BotFather test bot without another poller, webhook or active cloud session. Use a separate Telegram application ID and hash from [my.telegram.org](https://core.telegram.org/api/obtaining_api_id), a new private common vault and a second private channel for the test series. The bot needs permission to post. Avoid delete rights. Each test user starts this bot privately. The runtime compares the supplied bot name and token ID with getMe, rejects webhooks and verifies archive privacy and posting rights. Telegram cannot reliably identify a competing poller in advance. Never log out a production bot or redirect its updates.
- The default lightweight option uses the [aiogram packaging](https://github.com/aiogram/telegram-bot-api) of [Telegram Bot API](https://github.com/tdlib/telegram-bot-api) 10.5. This is a third-party image. [Dockerfile.telegram.lite](Dockerfile.telegram.lite) pins the ARM64 manifest by SHA-256, creates a private state directory and calls the binary directly as UID 10001. The pin fixes the selected bytes. It does not prove equivalence to source. Only proceed if that supplier is trusted for the staging credentials.
- Alternative supply path for an operator-controlled build machine with sufficient CPU, memory and disk **elsewhere**: build [Dockerfile.telegram](Dockerfile.telegram) from the reviewed official source and its submodules on native ARM64. Check version and `--files-dir`, export using `docker save`, transfer privately, independently verify SHA-256 and load into Oracle under a new unique staging tag. Supply its full local `sha256:…` image ID. The installer never invokes the C++ build. The application build installs binary Python wheels and distro FFmpeg only. No AI generation service runs. Keep any optional Studio service on a separate machine.
- Pick an unused loopback port, default `127.0.0.1:18091`. No firewall rule, public Bot API port, Docker daemon restart, swap setup, global prune, systemd service or production updater is needed. Keep `run_all.sh`, `update_all.sh`, the default Compose project and the old Caddy example out of this procedure.

## Admission and capacity

The entry point creates only `$HOME/tsu-lite-stage` with mode 0700, immutable-by-convention release directories, a private mode-0600 configuration, a generated application secret, unique Docker project and image tags, a fresh external SQLite volume, independent persistent Bot API state and disposable tmpfs volumes. Never print the private JSON, Docker environment or resolved Compose configuration. Docker administrators have access to credentials. The snapshot and state directories need encrypted storage.

| Service | CPU ceiling | Memory ceiling at startup | Scratch |
|---|---:|---:|---|
| Local Bot API | 0.25 | 1,280 MiB | 768 MiB auxiliary files and 64 MiB HTTP temporary files |
| Catalogue | 0.25 | 704 MiB | 320 MiB shared playback mount and 32 MiB temporary files |
| Worker | 0.40 | 512 MiB | 32 MiB temporary files, single-threaded input decode |
| Test bot | 0.10 | 192 MiB | 32 MiB temporary files |
| Total | **1.00** | **2,688 MiB** | Shared files count against memory when pages are allocated |

These are configured limits. Actual usage varies. No RAM is preallocated for the full cache. The host gate measures current `MemAvailable`, requires an additional 2 GiB reserve, checks the five-minute load average is below 1.25, and requires at least 12 GiB free on the Docker and checkout filesystems. Disk warnings and daily backup deferral start at an 8 GiB data reserve. The separate playback reserve is 48 MiB. Service log rotation is 2 MiB × 2 files per container. Builds and temporary snapshot helpers are additional short-lived workloads. Use quiet windows. Stop the test if other bots slow down.

| File ceiling | Bot API tmpfs | Playback quota / tmpfs | Combined service caps | Required available RAM |
|---|---:|---:|---:|---:|
| 200 MiB initial | 768 MiB | 256 / 320 MiB | 2,688 MiB | 4,736 MiB |
| 500 MiB optional | 1,152 MiB | 576 / 640 MiB | 3,392 MiB | 5,440 MiB |
| 1,000 MiB optional | 1,664 MiB | 1,088 / 1,152 MiB | 4,416 MiB | 6,464 MiB |
| 2,000 MiB optional | 2,816 MiB | 2,112 / 2,176 MiB | 6,592 MiB | 8,640 MiB |

The profiles use matching cache and process limits. Resizing selects size-specific volatile volumes while preserving the database. No automatic promotion. The three larger tiers may be unsafe on this shared host. Keep the 200 MiB profile if headroom or real device tests are inconclusive. Telegram documents uploads up to 2,000 **MB** with its official local API. The application's MiB ceiling does not expand Telegram's actual limits. The small HTTP temp space is intentional. Use Telegram posts and file IDs, never large multipart uploads into this daemon.

Telegram channels remain the permanent media store. App services mount the daemon files read-only. Playback uses SHA-256, one fill per digest, a 12-file limit, ten-minute idle expiry, and active-file locks. The daemon handles its own file lifetime within a separate hard limit. If it fills, pause intake, drain streams and uncertain writes, stop the whole staging project and restart it. Once all consumers have stopped the tmpfs mounts release their contents. Confirm the probe still retrieves a known Telegram original. Never delete channel messages, edit TDLib state or prune Docker volumes. See [storage behavior](TELEGRAM_VAULT.md).

## Integrate existing NGINX

The installer only renders `~/tsu-lite-stage/nginx-location.txt` from [nginx.staging.conf](nginx.staging.conf). No NGINX file is installed or reloaded. A server administrator should check the proposed test hostnames for conflicts, provision dedicated staging DNS and TLS certificates using the existing certificate process, and include this **location snippet** inside new staging HTTPS server blocks only. Never drop a location snippet at the top level of `conf.d` or into a production virtual host. Use the existing HTTP-to-HTTPS policy. Keep both production and test secrets out of access and error logs. Preserve existing virtual hosts, upstreams and certificates.

Review the diff, validate the combined configuration with `sudo nginx -t`, then perform an authorized graceful reload through the site's normal process. If it fails validation, leave the running instance untouched. To undo, withdraw only the newly added staging server blocks and snippet through the same validation process. Test HTTPS health, guest 401 at `/api/stories`, denial of website `/login`, correct Host forwarding and uncached 206 ranges. Confirm current production routes remain healthy. The location disables response buffering, proxy cache, proxy storage and temporary response files.

Set only the new test bot's Main Mini App and menu button in BotFather to the test Mini App HTTPS URL after checking TLS. Keep the independent website on a different hostname. If DNS was left blank, stop staging first and edit only `settings.STAGE_MINIAPP_URL` and `settings.STAGE_WEBSITE_HOST` in the private JSON using a secure editor. Use an HTTPS origin with trailing slash for the former and a bare host for the latter. Then start and verify again. Do not configure a real merchant handle. [UPI review](MANUAL_UPI.md) stays synthetic. Telegram Stars, UPI, hosted web payments, signups, provider reconciliation, publishing and promotions remain disabled.

## Operator commands over SSH

Run these on Oracle from `cd "$HOME/tsu-lite-stage"`. The installation block also supports preparation without startup. The no-restart policy prevents automatic restarts after host reboot or memory failure. Review capacity before resuming.

| Command | Expected result |
|---|---|
| `python3 control.py start` | Start a stopped staging stack after host checks. Verify mounts, private test identity and channel before starting worker and poller. |
| `python3 control.py health` | Check four services, enforced limits, OOM state, bot identity, mounted quotas, backups, SQLite and current CPU/RAM. |
| `python3 control.py nginx` | Print only the location snippet for the chosen port. |
| `python3 control.py backup` | Write a verified database and SHA-256 file under `state/snapshots`. |
| `python3 control.py stop --drained` | Stop only staging after intake and active transfers drain. Preserve all volumes. |

Check existing bot heartbeats, memory, disk space and latency before and after each start. Review **Owner Control Centre → Audience and campaigns → Storage and operational checks**. The monitor warns at 85% and on low free space. Owner Telegram alerts are optional. Use independent host monitoring as a failed worker cannot deliver its own alert.

If preparation stopped before `private.json` exists, preserve the directory, review the reported error and retry `python3 control.py install REVIEWED_FULL_SHA` from the fresh staging root after correction. If the config exists, use health and start instead of rerunning the installer. Never copy the live database or a production bot's settings to unblock staging.

## Live media acceptance

1. Create a test series, record rights and assign its new dedicated private channel. Send an authorized file with an explicit episode number as a document to prevent transcoding. Confirm successful indexing in the owner queue. A held external protected post must stay held.
2. Start with **100,000,000 bytes**, then **200,000,000 bytes**. Test distinct AAC M4A and H.264 MP4 inputs, including a real long decode. Compare the resulting digest to your local original. Use the real story ID and episode, for example `python3 control.py probe STORY_ID audio 1 100000000` followed by `python3 control.py probe STORY_ID video 2 200000000`. The probe makes a fresh getFile call, verifies size and SHA-256 against the licensed visible index, and records successful sizes. Exact 100 and 200 MiB fixtures are also accepted for the size gates.
3. Test signed Telegram login, one allowed preview, denied access after revocation, start/middle/end seeks, disconnects, duplicate requests and idle cleanup. Check owner alerts, cold and warm playback and the existing production bots during each test. Check again after a drained restart. Never pay to create test access.
4. Pause intake and let all transfers finish. Only if the above checks and headroom permit, use `python3 control.py resize 500 --drained`. A successful 500 MB probe unlocks the 1000 tier. Run the same drained resize with 1000 and probe a 1,000 MB file before considering 2000. The controller records size proofs. Record separate audio and video evidence in the acceptance log. Recheck capacity and health. Return with `python3 control.py resize 200 --drained`. Bigger tiers require fresh measurements each time.

## Database, GitHub updates and rollback

The worker keeps three rotating daily SQLite snapshots inside the staging data volume. Explicit snapshots include channel references and ledger records, without catalogue bytes. Online backup uses SQLite's backup API and checks integrity and foreign keys. Transfer the database and checksum to independent encrypted storage and verify there using `sha256sum -c NAME.sha256`. Local copies alone do not protect against disk loss. Retain the credentials and Telegram channel rights separately. The original bot is needed after recovery. Track growth of release images, old database slots and snapshots. No unattended cleanup of release data or other Docker resources is performed.

- **Before switching** pause staging intake, resolve uncertain archive copies, drain viewers and check the last health result. Run a backup and copy it off-host. Review the complete GitHub diff and the successful Actions run at the exact branch head. Do not follow moving tags, merge main or install a deployment runner.
- **Update** with `python3 control.py update REVIEWED_FULL_SHA --drained`. The control script verifies the branch SHA, builds a separate app tag, takes a final snapshot and restores into a newly allocated empty database volume. A successful candidate starts at 200 MiB. It retains the prior release and DB for rollback. The original lightweight controller and Bot API image stay pinned. Review controller, API or incompatible configuration changes separately before adoption.
- **Rollback** with `python3 control.py rollback --drained` after stopping new writes. It snapshots the current database and starts the previous image with its earlier database slot. Changes after cutover remain only in the newer slot and snapshot. Review and reconcile them before resuming intake. An update failure before the new worker/poller can start attempts a health-checked restart of the old release. A failure after startup becomes possible leaves staging stopped. Inspect external effects and the previous state before any restart. Avoid any global restart, deletion, volume reset or in-place database overwrite.

## Encrypted disaster recovery

Use the [single Termux installer](termux_stage.sh) once on a fresh isolated staging path. The pinned copy in PR #2 includes the reviewed SHA. The script leaves NGINX, production credentials, Docker volumes and existing bots untouched. No server installation has been performed by this review.

For a separate off-host export, provision only a trusted recipient **public** key in the staging user's GnuPG keyring. Verify its 40-character fingerprint independently. From the staging root run `python3 control.py encrypted-backup FULL_RECIPIENT_FINGERPRINT`. The controller verifies the database, SHA-256 and local key, then writes a private .db.gpg file without overwriting an existing export. Transfer the ciphertext and a separately authenticated checksum to an access-controlled off-host backup store. Keep the private key offline. The ordinary SQLite snapshots and local stage configuration remain sensitive plaintext. Protect their volume at rest, back up configuration separately to an encrypted secret store and plan retention. Do not send them via Telegram.

On a trusted isolated recovery host decrypt to a new private file, compare the trusted SHA-256, run SQLite integrity and foreign key checks and verify expected stories, grant counts, ledger entries, vault IDs and delivery states. Restore only to a new empty staging volume using the reviewed stage_runtime restore operation and no network. Keep the old volume. Confirm a known licensed object can be retrieved from Telegram and reconcile all uncertain or later actions before restarting any worker. A database backup contains Telegram references and metadata, never the remote audio/video catalogue. For lost references, seek another authorized delivery. The automated round trip is in [tests/encrypted_recovery.py](tests/encrypted_recovery.py).

If host space is low, pause intake, let streams finish and stop staging. Inventory only its snapshots and temporary storage. Verify off-host backups before applying a retention policy. Do not prune host Docker objects, stop unrelated workloads, weaken resource limits or overwrite the active database.
