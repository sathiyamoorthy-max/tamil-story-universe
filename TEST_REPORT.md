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
