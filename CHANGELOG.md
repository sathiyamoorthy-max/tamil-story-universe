## 2026-12-12 — PR 2 follow-up

- `telegram_auth.py`, `Dockerfile`, `import_qa.py` harden input handling, non-root file access and ASR transport.
- `intake_ops.py`, `telegram_vault.py`, `app.py`, `miniapp.html` add persistent download retries and owner paging.
- `payment_review.py`, `release_services.py` record decisions and report expiring scopes, late reviews and Stars.
- `studio.py`, `studio_cast.py` add speech spelling, timed text drafts and publication checks.
- Regression coverage in `test_release_followup.py`, `test_consolidated_release.py` and `test_payment_review.py`.

# Changelog

## 2026-12-11 — Consolidated review candidate

- `intake_ops.py`, `telegram_vault.py`, `video_library.py`, `import_episode.py`, `episode_versions.py`: durable pre-copy reservations, evidence-backed uncertain copy recovery, cancellation, global pause, bounded decoding, route and licensing revalidation.
- `app.py`, `miniapp.html`, `native_menu.py`, `owner_controls.py`, `customer_experience.py`: owner queue and Studio, story profiles and aliases, batched catalogue reads, Tamil-first navigation, mobile layout, browsing filters, light/dark themes and prior episode control.
- `payment_review.py`, `store.py`, `bot.py`: separately enabled owner refund requests, transactional receipt processing and reviewed sales windows.
- `studio.py`, `studio_documents.py`, `studio_mix.py`, `studio_image.py`, `studio_video.py`: editable original drafts, TXT/DOCX/EPUB/PDF extraction, PCM validation, cached chunk recovery, music ducking, private MP3/M4A, optional covers, FFmpeg video.
- `telegram_auth.py`, `worker.py`, `bot_heartbeat.py`, Docker and Compose: auth validation, browser security policy, atomic daily snapshots and background worker health.
- `test_consolidated_release.py`, `tests/miniapp_smoke.py`: regression and end-to-end synthetic verification. See [test report](TEST_REPORT.md).
