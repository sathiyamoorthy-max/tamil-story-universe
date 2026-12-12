> **PR #2 · 2026-12-12 · Staging only.** Use the [38-section acceptance matrix](ACCEPTANCE.md), [test evidence](TEST_REPORT.md), [provider guide](DEALER_GUIDE.md), [update policy](UPSTREAM_AUDIT.md) and [shared Oracle procedure](ORACLE_STAGING.md) for current status. Earlier entries are historical. Keep main, production deployment and payments on hold. Next external gates are dedicated staging identities, licensed 100/200 MB media, Android/iOS HTTPS playback, encrypted recovery, independent payment verification and release approval.

# Lightweight staging for the shared Oracle host • 2026-12-12

PR #2 continues from `4134b73`. Use [the revised staging guide](ORACLE_STAGING.md) and [one Termux block](termux_stage.sh) for the existing two-core, 11 GiB Ubuntu ARM64 server. The new profile starts at 200 MiB with 2,688 MiB of combined service limits, a one-core CPU budget and a private loopback listener. The old large-host example and Caddy setup do not apply here. There is no automatic Oracle rollout or payment activation. Staging remains unverified on the actual host. See [evidence](TEST_REPORT.md) for local tests and release blockers.

# Media storage audit • 2026-12-12

The latest PR #2 increment builds on `7d3b474`. Telegram channels hold the catalogue. The isolated [ARM64 rehearsal](ORACLE_STAGING.md) uses read-only daemon downloads and a separate bounded playback cache. The owner dashboard reports usage and storage alarms. See [verification](TEST_REPORT.md) and [operating limits](TELEGRAM_VAULT.md).

**Hold release.** Real Bot API credentials and channel rights, ARM64 native build, HTTPS, mobile clients, quota recovery under realistic load and bank evidence checks still need the staging operator. No production merge, Oracle deployment or payment activation. Earlier entries below are historical.

# Business and manual UPI review candidate • 2026-12-12

Continued from PR #2 at `3c0bafd`. The independent website has optional [manual QR orders](MANUAL_UPI.md) with a private receipt queue, corrections, two independent receiving-bank checks, grant and refund tracking. Only a human reviewer can confirm the bank entry. The hosted checkout retains provider verification and adds read-only missed-event checks. Telegram customer purchases remain Stars-only.

The Mini App includes expiry, 365-day packages, staff price proposals, owner approval, opt-in trials and one-use gifts. The dashboard shows INR totals by method and period, top paid stories, review counts, missing expected episodes and delayed deliveries. The earlier sections below describe past revisions.

**Release held.** Sample switches remain off. No main merge, Oracle rollout, live bank transfer, merchant test, real Telegram delivery or model deployment. See [tests](TEST_REPORT.md) and [acceptance work](TODO.md).

# Integrated review candidate • 2026-12-12 • second increment

**Code review ready. Production on hold.** Work continued from verified PR #2 and owner-auto-route-intake at 9bdc5c1. The previous status sections below are historical. No changes to Bot-copy-, main, actual customer databases or external accounts.

| Master sections | Implemented in the combined codebase | Outstanding acceptance |
|---|---|---|
| 1–4 | Existing authorized delivery plus signed batch bridge, local Bot API, direct range streams, checksums and file-backed backup | Actual upstream export, channel rights, API migration, cache quota and large-file load at target size |
| 5–8 | Shared player and library, website sign-in, independent hosted order flow, provider verification, dual review, expiry, dashboard, sales and queue evidence | Merchant webhook trials, disputes, real refunds, additional package types and richer management |
| 9–11 | Original outline, structured facts and recaps, casting, pronunciation, consent records, chapter import, audio recovery and QA gates | Real Tamil LLM, neural voices, trained reviewer, long-series validation and ASR |
| 12–14 | Prompt and seed reuse, image adapter, cached scene renders, ASR cues, landscape and vertical output, short clips and controlled audio release | Actual checkpoint, consistency review, animated scene generation and fully automatic vault publication |
| 15–17 | Platform adapters, owner schedule, metrics entry, INR goal, Tamil catalogue, registration, search and protected first-party playback | Provider approvals, automatic analytics, audience retention, token refresh and first-party merchant test |
| 18–21 | SQLite additions, recovery tests, storage checks, worker quotas, private mounts and Docker validation | ARM64 execution, staging restore, real failure drills, external monitoring and operator review |
| 22–25 | One branch, updated guides, model review, test evidence and continuation backlog | Review and separate deployment authorization |

Use [owner setup](RC_GUIDE.md), [Studio](AI_STUDIO_GUIDE.md), [test results](TEST_REPORT.md), [security](SECURITY_AUDIT.md), [deployment](DEPLOYMENT.md) and [remaining work](TODO.md).

# 2026-12-12 review candidate

**Hold production.** Based on the verified open PR #2 head `7b9d45cb1a4542143aa35614c5da57e6fcb13793`. The fetched main and the two all-in-one branches were ancestors, respectively 8, 23 (media-payment-v2) and 42 (review-video) commits behind. No parallel entitlement store or original-bot code was introduced. Earlier status entries describe previous builds.

This revision delivers bounded intake recovery, queue navigation, stronger login handling, commerce audit entries, renewal and sales indicators, Tamil pronunciation overrides, draft subtitles and a shared Studio publishing gate. See [tests](TEST_REPORT.md), [security](SECURITY_AUDIT.md), [owner steps](OWNER_GUIDE.md), [Studio](AI_STUDIO_GUIDE.md), [deployment](DEPLOYMENT.md) and [open scope](TODO.md). Production credentials, publishing and deployment remain outside this review.

# Project status — 2026-12-11

**Code review candidate. Production release on hold.** The starting revision was `624b8f35da9cc469d2677121e354fa9ab7efa2cb` on `owner-auto-route-intake`, the open PR #2 head and five commits ahead of the then-current `main` (`a661418`). The checkout was moved from `main` to that exact PR head before development. Bot-copy- was read at `1f2feee` and left untouched. All feature flags for live sales, Stars refund requests, optional providers and auto-publishing remain disabled in the sample configuration.

| Brief | Delivered or verified in this candidate | Remaining acceptance gate |
|---|---|---|
| P0 Security and reliability | Transactional copy reservation, signed login input bounds, Mini App CSP, receipt/refund transaction, worker and bot heartbeats, private backup behavior, existing migration and capacity fixtures | Real HTTPS/Telegram WebView, production log and permission review, review of downstream endpoints and restore drill |
| P1 Distribution | Approved owner/publisher intake, pause, cancel, per-story gaps, archived route checks, MP3/M4A/MP4 decode, mobile Tamil-first browsing, alias/profile controls, prior/next, resume, speed and access checks | Live authorized source/channel and large-file staging, archive reconciliation runbook, commercial concurrency and complete localization |
| P2 Administration and commerce | Owner queue, access controls, package prices, two-person Stars review, refund request gate and 1/7/30-day reviewed Stars totals, prior pricing preserved | Merchant Stars purchase, refund and reconciliation tests. Staff web access and partner credentials must be configured |
| P3 Original Studio | Manual and AI entry points, persistent story bible, prior sealed chapter context, voice chunk recovery, MP3/M4A, rights record, review, independent authorization, private audio preview | Run real Tamil LLM/TTS/ASR, measure compute and intelligibility, validate long-form canon and publish privately |
| P4 Visual and marketing | Private optional Stable Diffusion API adapter, FFmpeg 16:9/9:16 exports and Tamil SRT support, existing optional Telegram/Meta adapters remain | Checkpoints/licenses/private inference, verified video UX and remaining official platform integrations |
| P5 Expansion | Website account/checkout architecture and existing linked-account authentication | First-party onboarding and UPI reconciliation, full website/Android client and API versioning |

Read [test results](TEST_REPORT.md), [release checklist](RELEASE_CHECKLIST.md) and [remaining work](TODO.md). PR review and CI precede any change to production.
