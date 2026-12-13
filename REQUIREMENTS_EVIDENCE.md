## Channel and UI revision after 357db3b

[Updated owner and customer guide](CHANNELS_TA.md). The owner reports 357db3b running. No new live access is implied. test_channel_release.py exercises 100 simulated channels, source binding, gaps through a synthetic 3400 label, resumable metadata pages, two verified FFmpeg tracks, both import queues, unauthorized actions, simple gift, ten-episode navigation, typed media selection and expiry. tests/history_contract.py checks optional Telethon file conversion without logging in. Real channel history, protected delivery on customer devices, Android keyboard behavior, Oracle resource usage and restart still require direct evidence. The new controller first checks an online SQLite backup, then obtains a cold snapshot and a new live receipt in a separately authorized maintenance window.

# Release evidence and outstanding checks

Scope covers the final 28 sections and prior release, staging, manual UPI, storage and automation requests. A reference to a test names reproducible coverage, not a claim of a live deployment. The authoritative candidate and CI links are pinned on PR #2. Never use a green row here as an approval.

| Section | Implementation and reproducible evidence | Real-world boundary |
|---|---|---|
| 1 · Checkpoint | Git history, PR #2, TEST_REPORT.md, PROJECT_STATUS.md, controller journal | Owner reported c7dff70 on e8f4ff6 exited 0, six native events, restored 8a911a6 and verified encrypted restore. Historical only. |
| 2 · Isolation | miniapp_mode.py, test_bot_only.py, test_release_policy.py | Cloud audit cannot inspect Oracle credentials, records, NGINX or host state. |
| 3 · Keyboard | native_menu.py and test_native_rollout.py walk generated menus and keyboard options | Android, iOS and Desktop clients must be observed. The icon is client-controlled. |
| 4 · Customer | telegram_panels.py, chat_library.py, test_compact_menu.py, test_native_audit.py | Official channel requires PUBLIC_CHANNEL. Offers and preferences depend on configured rights and services. |
| 5 · Owner | test_full_native_routes.py, test_native_rollout.py, test_business_controls.py | Actor checks, separate reviewers, no bot button to deploy. Client coverage of data-dependent panels remains open. |
| 6 · Originals | UPSTREAM_AUDIT.md, upstream_watch.py and test_release_policy.py | No reuse licence confirmed. All three original main SHAs unchanged in this review. No running processes inspected. |
| 7 · Adapters | provider_hub.py, owner_media_intake.py, catalogue_adapters.py, test_native_rollout.py | Independent approved channels and signed export intake, no direct control of upstream bots. Requires source consent and actual material. |
| 8 · Dealers | dealers.py, native_office.py, test_dealers.py | Owner must enter real permissions, renewal dates and replacement channels. |
| 9 · Comparison | test_dealers.py and signed export integration test | Real sparse inventory, not max episode. Unresolved edition, format, checksum or release conflicts must remain held. |
| 10 · Sync | dealer_scans, dealer_waiting, intake_ops.py, worker.py, test_intake_ops.py | Serial worker and scheduled rescans. No automatic download from metadata alone. Private push feed needs provisioning. |
| 11 · Storage | telegram_vault.py, media_cache.py, media_monitor.py, test_media_cache.py, test_telegram_vault.py, test_native_rollout.py | Confirm private bot admin, rights, copy and restore on real channels. Cache cleanup affects local files only. |
| 12 · Scale | gateway.py, tests/media_matrix.py, ORACLE_STAGING.md, test_release_policy.py | Simulated fixture sizes are not transfers. Real 100 → 200 → 500 → 1000 → 2000 MB checks remain gated by official local API, authorized originals and resource readings. |
| 13 · Stories | media_controls.py, customer_experience.py, cover_art.py, chat_library.py, test_bot_only.py | Catalogue metadata is not an inventory of licensed available stories. |
| 14 · Plans | business_controls.py, renewal_ledger.py, media_passes.py, test_rolling_pass.py, test_native_rollout.py | Monthly default 30, configurable 28–31 for new orders. Revalidate on a current Oracle snapshot. |
| 15 · Money | payment_review.py, webshop.py, manual_upi.py, MANUAL_UPI.md, test_payment_review.py, test_manual_upi.py | Native sales disabled. No live Stars, QR, UTR, webhook, settlement or refund test claimed. No entitlement from user claims. |
| 16 · Retention | rewards.py, referral_credit.py, campaigns.py, worker.py, test_rewards.py, test_subscriber_channel.py | No external alerts, credits or campaigns activated. Existing opt-in subscribers only. |
| 17 · Access | test_bot_only.py, test_native_rollout.py use real codecs and synthetic Telegram transport | Verify ordinary user scopes, stolen callbacks, expiry, revocation and protected audio/video on devices. No retroactive DRM. |
| 18 · Business | native_office.py and telegram_panels.business_report, existing payment/expense ledgers | Distinguish Stars, INR, refunds and costs. No exchange rate or revenue guarantee. |
| 19 · Studio | AI_STUDIO_GUIDE.md, studio*.py, universe.py, test_studio*.py, test_consolidated_release.py | Long series supported by per-episode state, no 1000-episode real render claimed. No heavyweight worker on production. |
| 20 · Tamil voice | MODEL_REVIEW.md, studio_tts.py, studio_cast.py, studio_qa.py | Indic Parler model, licence and human pronunciation/continuity review needed. Synthetic audio and eSpeak are not neural acceptance. |
| 21 · Campaigns | campaigns.py, meta_marketing.py, test_meta_marketing.py, test_channels.py | Provider approval, rights, token expiry, measured delivery and safe retry review needed. Unknown outcomes quarantined. |
| 22 · References | upstream_watch.py, test_release_policy.py, signed adapter round-trip | Isolated local signed export checks run on eligible updates. Changes to code, permissions or dependencies are held. No execution of unknown upstream code, unattended source replacement or unapproved promotion. |
| 23 · Oracle | operations.py, media_monitor.py and controller preflight | Recheck ARM64, Docker architecture, live headroom, backup space and active services. No reboot or OS changes. |
| 24 · Updates | ops/same-bot-release workflow and ops/ci-gate.sh. Main push CI, protected tag, reviewer, exact image, one-use approval and single poller | Environment, protected refs, runner, effective repository variables and deployment authority must be confirmed. Legacy deploy must stay skipped. |
| 25 · QA | Application unittest discovery, encrypted recovery and Docker smoke via GitHub. Separate controller integration with mocked transport. | Browser, handset, authorized files, paid events and Oracle are separate evidence classes. |
| 26 · Live | Bot-only controller on ops/same-bot-release. Check actual session, restored journal, exit status and matching fresh receipt. | New owner trial mandatory. No permanent deployment, restart or promotion proof yet. |
| 27 · Setup | NATIVE_ROLLOUT_TA.md and the exact SSH entry on PR #2 | Owner supplies only missing permissions and channel IDs locally. Server worker continues independently of Termux. |
| 28 · Handoff | PR #2, Tamil release guide and this matrix | Record redacted UTC evidence and reviewers separately. No secrets, raw Telegram updates or private customer media in Git. |

## Prior release decisions

Keep independent website and Mini App profiles optional. Keep original Docker volumes and service identifiers for recovery. Never run the old updater or a second poller during handoff. Do not migrate transport during the release. Database restore requires current verified evidence and reconciliation after exposure. Verify a protected test channel and a consenting non-owner account before sales. Verify retained volumes and service health after an authorized restart before calling the deployment permanent.
