# Changelog

## 2026-12-11 — Consolidated review candidate

- `intake_ops.py`, `telegram_vault.py`, `video_library.py`, `import_episode.py`, `episode_versions.py`: durable pre-copy reservations, evidence-backed uncertain copy recovery, cancellation, global pause, bounded decoding, route and licensing revalidation.
- `app.py`, `miniapp.html`, `native_menu.py`, `owner_controls.py`, `customer_experience.py`: owner queue and Studio, story profiles and aliases, batched catalogue reads, Tamil-first navigation, mobile layout, browsing filters, light/dark themes and prior episode control.
- `payment_review.py`, `store.py`, `bot.py`: separately enabled owner refund requests, transactional receipt processing and reviewed sales windows.
- `studio.py`, `studio_documents.py`, `studio_mix.py`, `studio_image.py`, `studio_video.py`: editable original drafts, TXT/DOCX/EPUB/PDF extraction, PCM validation, cached chunk recovery, music ducking, private MP3/M4A, optional covers, FFmpeg video.
- `telegram_auth.py`, `worker.py`, `bot_heartbeat.py`, Docker and Compose: auth validation, browser security policy, atomic daily snapshots and background worker health.
- `test_consolidated_release.py`, `tests/miniapp_smoke.py`: regression and end-to-end synthetic verification. See [test report](TEST_REPORT.md).
