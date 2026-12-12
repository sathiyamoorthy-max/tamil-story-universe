> **PR #2 · 2026-12-12 · Staging only.** Use the [38-section acceptance matrix](ACCEPTANCE.md), [test evidence](TEST_REPORT.md), [provider guide](DEALER_GUIDE.md), [update policy](UPSTREAM_AUDIT.md) and [shared Oracle procedure](ORACLE_STAGING.md) for current status. Earlier entries are historical. Keep main, production deployment and payments on hold. Next external gates are dedicated staging identities, licensed 100/200 MB media, Android/iOS HTTPS playback, encrypted recovery, independent payment verification and release approval.

# 2026-12-12 • current priorities

The [integrated status matrix](PROJECT_STATUS.md) and [open work](TODO.md) supersede the older phase list. Local Bot API, signed drop, web account, hosted checkout, production and campaign adapters now exist. Their external acceptance remains gated.

# P0–P4 master backlog (41 requirements)
Status: Implemented = code exists, not live verified; Partial = further development needed; Blocked = external setup/permission; Pending = not implemented.

## P0
- Blocked: Pocket FM authorized API integration
- Blocked: Pocket FM mobile/email official account login
- Partial: Local catalogue and optional authenticated remote HTTPS publisher discovery; real publisher feed required
- Partial: Complete AI & human catalogue (110 initial unique names; spelling/variants unverified)
- Partial: Authenticated remote publisher feed, signed media download with checksum, trusted inbox and retry/quarantine; provider integration pending
- Partial: Optional ASR transcript comparison against authenticated reference text; live model and semantic matching unverified
- Partial: Audio fingerprint (decoded PCM hash, no fuzzy matching)
- Partial: Expected-episode index, missing report and signed feed recovery for available media; real provider test pending

## P1
- Partial: First-party email and optional Twilio SMS OTP for existing Telegram-linked users; provider tests/new-account onboarding pending
- Partial: Advanced streaming protection/DRM (session-gated HTTP, no DRM)
- Partial: Device/session limit (optional single login)
- Implemented: Optional India calendar-month subscription (default 30 days)
- Implemented: Optional 30-day Telegram recurring Stars invoice, receipt validation, cancellation and reminders; provider checkout/refund reconciliation test pending
- Blocked: Live payment/refund test
- Implemented: Optional dedicated announcement-channel join request and expiry revocation for tracked all-story subscribers; live permissions/test pending

## P2
- Implemented: Optional noncash points wallet and story redemption, operator-configured offers
- Partial: Referral attribution and operator-reviewed noncash credit; automatic abuse checks and cash payouts not implemented
- Implemented: Limited-use promo codes and fixed-membership Stars combo orders; live purchase test pending
- Implemented: Content-based recommendations and optional local-model ranking of allowed catalogue candidates; real model test pending
- Implemented: Optional opt-in episode notifications, at-most-once attempts; live test pending
- Partial: Authenticated report and queue UI/API, CLI; full controls pending
- Implemented: FAQ support and optional local-model question classification with vetted answers; real model test pending
- Implemented: Optional official Graph API Facebook text/Instagram image daily promotion with rights gate and duplicate prevention; live account test pending

## P3
- Implemented: Continue listening
- Implemented: Sleep timer (30 min)
- Implemented: Playback speed control
- Implemented: Favourite stories
- Implemented: Listening history API
- Implemented: Story request system
- Implemented: Keyword suggestions and optional bounded local semantic genre classification; real model test pending
- Partial: Author/studio directory UI, no dedicated profile pages
- Implemented: Trending stories list UI/API

## P4
- Blocked: Oracle live deployment
- Blocked: Domain/HTTPS configuration
- Blocked: Telegram bot token setup
- Blocked: Public/main channel integration
- Blocked: Automatic GitHub deployment live test
- Partial: Private database/audio backup and isolated checksum-verified restore CLI with synthetic test; actual offsite setup pending
- Partial: CI Docker restart smoke test configured; live recovery still pending
- Partial: CI functional, Docker smoke, and 1,200-story / 12,000-episode synthetic capacity test; production load/security testing pending
- Blocked: End-to-end real customer purchase

No live commerce is authorized by this checklist. No Pocket FM credential collection, scraping, or unauthorized access. 

## P5 — Original AI story studio and multi-platform expansion
- Partial: Original story writing via configured Ollama/DeepSeek API; queued jobs, previous approved chapter context.
- Partial: Indic Parler Tamil narration endpoint, chunked audiobook rendering, loudness and duration checks; real model inference not tested.
- Partial: Original episode publishing into the existing licensed library after operator approval.
- Blocked: Pocket FM and Kuku FM documented partner catalogue/audio and official delegated login APIs.
- Partial: Optional private faster-whisper ASR transcript matching, daily original series scheduling, admin bot status. Real model tests pending.
- Partial: Separate model continuity review and optional rights-cleared BGM mixing; production inference and audio review pending.
- Partial: Opt-in original-only unattended release requires two passing QA checks and per-series rights approval; live model testing pending.
- Partial: Stock Tamil dialogue/narration voice profiles preserving script; actual multi-character casting and voice quality test pending.
- Partial: Optional keyword-triggered licensed sound effects, chunk-time cues, and mixing; real audio quality validation pending.
- Partial: Same-host concurrent studio job leases (1–4 workers), internal exact/approximate duplicate script checks and review artifact integrity; distributed GPU benchmarking and external originality assurance unavailable.

## Primary Telegram audio vault
- Implemented: authorized channel-post queue, exact title/episode aliases, MP3 integrity and duplicate checks, protected private vault copy, entitled range playback without persistent server audio. Live configuration and tests pending.
- Existing historical audio must be supplied through authorized reposts; protected third-party posts are held. Cloud file limit 20 MB. No general private bot history access. No absolute anti-copy guarantee.

- Implemented: Hybrid Telegram vault routing using optional dedicated story-channel mapping, common fallback, in-place owned archive indexing and channel/story mismatch rejection. Live channels not configured.

## All-in-one media and pricing
- Code: separate audio/video episodes, MP3/M4A/MP4 vault detection, Mini App video playback and chat video mode; actual Telegram media test pending.
- Code: series monthly/lifetime packages and genuine Stars receipt queue with two distinct owner/admin approvals; live payment/refund testing pending.
- Implemented for review. [Independent website QR checkout](MANUAL_UPI.md) uses screenshot and UTR evidence, manual bank matching and dual review. Real bank acceptance remains pending. Telegram checkout uses Stars.

## Consolidated candidate update — 2026-12-11

The master brief and source review have been reconciled into [project status](PROJECT_STATUS.md) and [remaining work](TODO.md). The candidate includes the durable Telegram copy boundary and owner pause/cancel controls, provider-gated Stars refunds, responsive Tamil-first Mini App, manual original drafts, MP3/M4A and private FFmpeg video production. Keep real provider and Oracle validation separate from mocked and synthetic results. Earlier queue, browser and Studio notes above reflect earlier revisions.

## 2026-12-12 checkpoint

See [candidate status](PROJECT_STATUS.md), [remaining P0–P5 work](TODO.md) and [verification](TEST_REPORT.md). Keep customer deployment on hold pending the recorded external checks.
