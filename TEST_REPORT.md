# Shared-host Oracle rehearsal • 2026-12-12

Based on PR #2 at `4134b73`. No live Oracle access, Telegram credentials or bank data were used. [Installation and acceptance instructions](ORACLE_STAGING.md) describe the current lightweight profile. The large-host figures further down apply only to the earlier candidate.

| Check | Result |
|---|---|
| Automated tests | 143 baseline and 159 after this increment. The new checks cover available-memory, disk, CPU and controller gates, project and volume boundaries, duplicate install protection, reviewed SHA selection, recovery into a fresh slot, alert reserves, retention, failing health checks, bot identity, existing webhook refusal and promotion gates. The Termux test substitutes the SSH, Git and Docker commands. |
| Media | UID 10001 in a network-isolated local x86-64 container. The loopback getFile fixture exercised 100,000,000 and 200,000,000 bytes each for AAC and H.264 with 320 MiB and 768 MiB tmpfs ceilings. Four ranges shared one playback retrieval. Source bytes survived cleanup. A 500 MB message was held before download. These are generated short tracks with padding. |
| ARM64 | Verified the pinned ARM64 image manifest. With QEMU user-mode emulation and networking disabled outside the container, the ARM64 executable reported Bot API 10.5, supported local mode and separate auxiliary and temporary paths, and opened the local listener with dummy application settings. This does not establish native hardware performance, Telegram login or transfer success. |
| Containers and NGINX | All three Compose profiles rendered with separate read-only mounts and explicit CPU, RAM and process ceilings. An offline x86-64 smoke test used the existing application base with updated code. It verified app health, anonymous denial, cache writes, snapshot transfer, new-volume restore and repeat-restore refusal. A disposable NGINX container accepted the location in a test server block. The target's combined TLS configuration has not been loaded or changed. |
| Regression | Mini App, website and synthetic UPI Chromium checks passed. The 32,421,365-byte range test passed 40 reads and revocation. Compile, shell, JavaScript and whitespace checks passed. Strict pip-audit reported no known vulnerabilities in resolved Python requirements. |
| Open checks | The local Docker daemon lacks resource enforcement. Verify host controller support, free memory, actual cgroup limits, latency of existing bots, DNS and certificates, dedicated bot and channel rights, real 100 and 200 MB transfers, long playback and encrypted off-host recovery on Oracle before considering any larger tier. |

Run `python -m unittest -v`, `python tests/media_matrix.py --lite` and `bash tests/stage_config.sh` in an isolated checkout. CI builds the lightweight application and runs `bash tests/stage_smoke.sh tsu-lite-ci:app` in a disposable Docker environment. Never run the general smoke suite in a production directory.

# Pre-deployment media audit • 2026-12-12

Reviewed PR #2 at `7d3b474` with a clean index, working tree and matching remote head. The 129-test baseline passed. This increment adds 14 automated cases. All tests used generated or synthetic data. **Hold release pending [live staging acceptance](ORACLE_STAGING.md).**

| Verification | Evidence |
|---|---|
| Automated suite | 143 passed. Covers LRU and idle eviction, file and byte limits, low free space, orphan and active partial files, process exit, concurrent download suppression, lock timeout, changed bytes, invalid sizes, hidden paths, crash and filesystem failures, cancellation, HEAD and 416 release, alerts, policy, reference-only restore and probe refusal. |
| Large media | In an x86-64 container running as UID 10001 with read-only root, separate tmpfs filesystems and external networking disabled, both AAC M4A and H.264 MP4 passed at **100,000,000, 200,000,000, 500,000,000, 2,000,000,000 and 2,097,152,000 bytes**. Ten independent generated files. A one-byte overrun is rejected by a separate boundary test. |
| Transfer path | Each fixture used a loopback HTTP implementation of the official local getFile response contract with an absolute token-scoped path. One getFile for authorized channel ingestion, one for four simultaneous playback ranges, and one deliberate independent probe after eviction. Checked 206 bytes and headers, anonymous 401, revoked 403, idle removal, source SHA-256 and size. No Telegram upload or genuine Telegram getFile was performed. |
| Recovery | A separate-filesystem SQLite backup restored into a fresh target with both audio and video references. A changed manifest count was rejected. No catalogue blobs were exported in Telegram-only mode. |
| Browser and business | Mini App, website and synthetic UPI Chromium checks passed. The dashboard displayed a simulated storage warning and usage. Tested QR decoding, two reviewer identities, activation, INR sales, pricing, trials, gifts, host isolation and unauthorized requests. No bank confirmation or transfer. |
| Other checks | 32,421,365-byte H.264 exercise passed 40 ranges and revocation. Tamil voice QA resumed 55 chunks and exported 792.24 seconds. Python compilation, JS and shell syntax, Git whitespace and strict pip-audit passed. No known vulnerabilities were reported for the resolved Python requirements. |
| Containers | Disposable Compose smoke passed health, guest denial, restart and database seeding with the offline wheel overlay. The ARM64 configuration rendered with synthetic values. Caddy 2 validated the staging configuration offline. Native ARM64 build, live daemon and certificate issuance remain untested. |

The size matrix uses short valid tracks with physically written ISO BMFF free boxes. It exercises real byte counts, FFmpeg validation, file hashing, copying, range reads and cleanup. It cannot establish upload acceptance, sustained long-video decoding performance, network throughput or Oracle capacity. The 2,000 MiB application boundary is distinct from Telegram's documented 2,000 MB upload limit.

Run the full matrix with at least 2,000 MiB each for scratch source and playback, plus overhead. The short mode is included in CI. Run isolated with no actual credentials.

```bash
python -m unittest -v
python tests/media_matrix.py --small
python tests/media_matrix.py
bash tests/stage_config.sh
docker run --rm -i --network none caddy:2-alpine caddy validate --config - --adapter caddyfile < Caddyfile.staging
```

Earlier reports below describe earlier revisions.

# Business upgrade verification • 2026-12-12

Resumed the open PR at `3c0bafd` after checking the working tree, index, stashes and remote ref. The local base had 116 passing tests. Results below use temporary accounts and synthetic data. No merchant, bank, Telegram delivery or production environment was used.

| Check | Observed result |
|---|---|
| Python 3.12 | 129 unit and integration tests passed. New cases cover locked quotes, host and account isolation, image and UTR replay, malformed uploads, evidence correction, late or held payments, staff revocation, concurrent approval, refund recalculation, schema migration, price proposals, trials, gifts and mocked provider recovery. |
| Chromium | All three browser scripts passed. Mobile at 390×844 and desktop at 1280×900. Read the QR back with an independent decoder, verified each URI field, uploaded a generated PNG, confirmed playback returned 403 before final approval and 200 afterwards, and checked the INR dashboard, price approval, trial configuration and gift cancellation. Local email sink and synthetic Telegram SDK identities only. |
| Syntax and dependencies | Python compile, both standalone JS files, inline JS, all five shell scripts and Git whitespace checks passed. Strict pip-audit reported no known vulnerabilities in requirements.txt. |
| Media | 32,421,365-byte generated H.264 file. All 40 ranges across four clients matched. Median and p95 were 20.24 and 38.09 ms on an isolated repeat, with revocation returning 403. A concurrent-suite run reached 255.68 ms p95. CPU Tamil speech preview resumed 55 chunks and exported 792.24 seconds of synthetic QA input to audio. |
| Catalogue | With 1,200 added licensed stories, 12,000 episodes and wildcard access, one blocked story was excluded from 1,199 unlocked entries. Twenty warmed in-memory catalogue calls had a 15.86 ms median and 23.85 ms p95, excluding HTTP. |
| Local Docker | The inner PyPI client rejected the managed certificate chain. An isolated run with TLS-downloaded wheels and compose.offline.yaml passed catalogue and worker health, unauthenticated denial, seeded database and restart. This smoke run preceded the last promotion and reconciliation changes. Check GitHub Actions for the online build at the final revision. |

Install requirements.txt and optional test tools Playwright, zxing-cpp (tested with 3.2.2), pip-audit, espeakng-loader 0.2.4, Chromium, Node and FFmpeg. Use an isolated checkout without credentials. The earlier reproduction instructions below apply with these additional checks.

```sh
node --check commerce.js
python tests/upi_smoke.py
```

A genuine end-to-end settlement, dispute, refund, mobile WebView, SMTP, bank reference preservation and the target Oracle ARM64 runtime remain unverified. Earlier reports follow.

# Verification • 2026-12-12 • integrated candidate e33e6ec

Earlier reports below are historical. At the start, verified GitHub PR #2 and fetched development head both resolved to 9bdc5c1. All 102 baseline tests passed. No production data, live provider accounts, model billing or customer publication were used.

| Test | Actual local observation |
|---|---|
| Python 3.12 | 116 automated tests passed in 8.199 s. Covers audio/video verification, intake overlap, signed bridge, uncertain copies, restart, grant isolation, payment review, refund, staged restore and migrations. |
| Security | pip-audit --strict -r requirements.txt returned no known vulnerabilities for the resolved application requirements. Python compileall, Node syntax, individual bash -n checks, diff whitespace and static scan passed. Optional AI environments, OS and external services remain separate review items. |
| Mini App | Real Chromium with signed fixtures and mocked Telegram JS. 390×844 and 1280×900. Playback, activity report, owner chapter plan save/reload, draft, import paging and guest denials passed. |
| Website | Chromium 390×844. Rendered Tamil title pages, registration with an isolated email sink, session, denied guest access, blocked Telegram checkout on web, disabled web checkout, subscription view and logout passed. No real email was sent. |
| Large media | FFmpeg generated a 32,421,365-byte lossless H.264 MP4. Decode and SHA 1.296 s. Forty verified 64 KiB Flask ranges with four clients, median 19.32 ms and p95 34.63 ms. Python peak RSS 42,192 KiB. Remote blob checksum copy passed. Revocation returned HTTP 403. Local data and mocked getFile, no external transfer. |
| Catalogue | In-process authenticated test with 1,200 added stories and 12,000 episodes. Twenty requests after warm-up. Median / p95 19.0 / 25.7 ms serial, 193.1 / 255.4 ms with four clients. Excludes network and media delivery. |
| Tamil voice | CPU eSpeak NG male and female variants generated speech from Tamil text. The interruption fixture resumed without rewriting the first WAV. 55 chunks produced 792.24 s at configured 1.3 speed with synthetic backing and effects. MP3 stage 61.68 s wall time including the deliberate interruption. Python peak RSS 29,212 KiB excludes child FFmpeg processes. M4A export 12,840,065 bytes. Repeated QA prose does not establish natural narration quality. |
| Visual tools | Real FFmpeg encoded and validated landscape and portrait H.264/AAC with Tamil SRT plus a one-second vertical clip. Mock image endpoint returned a generated solid PNG. No diffusion inference. |
| External protocols | Mocked Telegram, merchant, social and language model responses. Rejected mismatched prices, duplicate activation, invalid signatures, stale canon and revoked consent. Live provider schemas and delivery require staging. |
| Docker | Local Compose smoke passed with compose.offline.yaml, previously downloaded trusted wheels, and the checked-in recipe. Catalogue and worker healthy, anonymous HTTP 401, seeded database checks and restart passed. This run preceded the last outline form change. CI runs the online recipe at the PR commit. Local mount overlay validated with fixture paths. Python 3.12 slim manifest advertises linux/arm64/v8. No actual ARM64 or Oracle execution. |

### Reproduce in an isolated checkout

Install requirements.txt, Node, FFmpeg, Noto Tamil fonts, Chromium, Playwright, pip-audit and optional espeakng-loader==0.2.4. Set TSU_TEST_CHROMIUM to the Chromium executable. Do not load real secrets. Run the following in the repository root.

```sh
python -m compileall -q .
python -m unittest -v
python tests/miniapp_smoke.py
python tests/website_smoke.py
python tests/large_media.py
python tests/tamil_voice.py
pip-audit --strict -r requirements.txt
node --check website.js
git diff --check
```

Run bash smoke_test.sh only in an isolated checkout without .env and with no existing tsu-smoke project. Its teardown deletes its disposable volume. GitHub Actions is the authoritative per-commit online build record.

# Verification — 2026-12-12

The following observations supersede the older local baseline below.

| Check | Evidence |
|---|---|
| Source | Fetched the development branch, verified SHA against open PR #2, then ran 96 passing baseline tests at 7b9d45c. |
| Candidate | Python 3.12, `python -m unittest -v` passed 102 tests in 6.432 seconds. Includes concurrent copy reservations, staged backup restore, migrations, signed login, amount and grant isolation, synthetic refund, retry restart and blocked publishing. Python compile, Node inline script checks, individual bash syntax checks and git diff whitespace checks passed. |
| Browser | `TSU_TEST_CHROMIUM=/usr/bin/chromium python tests/miniapp_smoke.py` passed with local HTTP, synthetic signed identities and mock Telegram SDK. Owner 390×844, guest 1280×900. Covered Tamil search, playback and speed, 101-row queue pagination, pause, action-inbox sales, Studio draft and denial of guest access. |
| Media | Local FFmpeg ran on generated PCM tones, image and Tamil subtitle fixtures. MP3, M4A, both MP4 orientations and draft SRT generation passed. No speech model or live customer media was used. |
| Local performance | In-process Flask test clients, 1,200 added stories, 12,000 added episodes, one warm-up, 20 authenticated GET /api/stories requests per run. Median / nearest-rank p95 was 16.7 / 22.7 ms serial and 166.0 / 242.2 ms with four clients. Excludes network, Telegram and media delivery. |
| Packages | pip-audit -r requirements.txt reported no known vulnerabilities for the resolved Python dependencies. Container OS, optional model runtimes and weights require separate review. |
| Docker | Local Docker smoke passed with scratch-only offline wheels downloaded over TLS and the apt install layer moved last for VFS disk capacity. Both catalogue and worker became healthy. Guest catalogue access returned 401. Preflight, seeded catalogue and health after restart passed. The original online path hit the managed PyPI CA trust error. CI must verify the checked-in recipe. |

Real Telegram, merchant settlement and refunds, provider accounts, original Tamil voice quality, external GPU workloads, ARM64 execution, Oracle runner access and production restore were not exercised. No publishing, customer announcements or deployment.

# Verification — 2026-12-11

| Check | Observed result |
|---|---|
| Exact starting PR head `624b8f3` | 87 tests passed locally. GitHub baseline unit and Docker checks were green. |
| Candidate unit and integration suite | 96 passed on Python 3.12, including concurrent vault reservations, uncertain copy restart, independent archive reconciliation and cancellation, original document extraction, Studio session controls, a mocked provider refund reconciliation, and batch catalogue access parity. |
| Real media tools, synthetic inputs | FFmpeg decoded MP3/M4A and encoded/decoded 16:9 and 9:16 H.264/AAC MP4 with a Tamil SRT fixture. Verified checksums and track lengths. The TTS endpoint was mocked with a generated PCM tone; no model produced speech. |
| Capacity/recovery fixtures | Existing SQLite 1,200-story / 12,000-episode synthetic capacity test, staged restore, checksum corruption rejection and prior-schema migrations passed. These do not measure production throughput. |
| Local catalogue latency | A Flask in-process authenticated `/api/stories` probe on synthetic 1,200-story / 12,000-episode data measured a 15.3 ms serial median (10 requests) and 141.8 ms with four concurrent clients (12 requests). Before batching the same probe measured 40.2 ms and 919.0 ms. Response size was 422,407 bytes. No network or media throughput was measured. |
| Local browser | Chromium 390×844 and 1280×900 using real HTTP requests, a mock Telegram WebApp SDK and signed fixture logins. Tamil author search, Originals filter, language/theme, range prompt, media Range 206, prior episode, speed, import pause, Studio draft and guest access denials passed. |
| Python, JS and shell syntax | Python compile, inline Node syntax and individual shell syntax checks passed. |
| Python package audit | `pip-audit --strict -r requirements.txt` reported zero advisories for eight resolved packages. |
| Local Docker | Default build in this managed runtime hit PyPI certificate trust. A scratch-only wheelhouse build succeeded with dependencies downloaded through normal TLS, then the second VFS container creation hit the runtime disk limit. GitHub CI is the verification source for the unmodified candidate Dockerfile. |
| ARM64 compatibility | Docker manifest contains `linux/arm64/v8` for `python:3.12-slim`. No ARM64 runtime execution here. GitHub runner-list access returned 403 and the observed production `main` deployment job remained pending. |

Run locally:

```sh
python -m pip install -r requirements.txt
python -m compileall -q .
python -m unittest -v
for script in run_all.sh update_all.sh enable_updates.sh smoke_test.sh diagnose.sh; do bash -n "$script"; done
```

To repeat the Mini App smoke test, install Playwright with bundled Chromium or set `TSU_TEST_CHROMIUM` to an installed executable, then run `python tests/miniapp_smoke.py`. The test creates temporary identities, media and SQLite state and uses no Telegram or payment credentials. For isolated Docker staging use a clean checkout with no `.env` and `bash smoke_test.sh`.

Live tests were outside this run: Telegram channels and WebView, Stars purchase/refund, SMTP/SMS, AI model inference, publisher feeds, social accounts, offsite backup and Oracle production deployment.
