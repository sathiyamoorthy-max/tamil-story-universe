> **PR #2 · 2026-12-12 · Staging only.** Use the [38-section acceptance matrix](ACCEPTANCE.md), [test evidence](TEST_REPORT.md), [provider guide](DEALER_GUIDE.md), [update policy](UPSTREAM_AUDIT.md) and [shared Oracle procedure](ORACLE_STAGING.md) for current status. Earlier entries are historical. Keep main, production deployment and payments on hold. Next external gates are dedicated staging identities, licensed 100/200 MB media, Android/iOS HTTPS playback, encrypted recovery, independent payment verification and release approval.

# Tamil Story Universe — release candidate checklist
Updated 2026-12-10. Code does not equal live readiness.
## Implemented in candidate (verify latest CI)
- Customer: catalogue/search, audio/video/original filters, favorites, resume, auto-next, playback speed, sleep timer, library, account, order history, configured single/all/combo Stars checkout, owner-selected free previews, optional renewal reminders and support ticket inbox.
- Commerce: rolling weekly 7 days/monthly 30 days/lifetime, genuine Stars receipt + independent admin then owner, refund-aware new renewal ledger, price snapshots, duplicate checkout, access expiry, per-customer block, no client-side access grant.
- Owner: series drafts, renames, rights attestation, prices, sale/playback toggles, archive/restore, per-episode hide/restore, verified private destination and historic routes, authorized publisher alias mapping, review queue, permissions, audit, global offers, support replies.
## Engineering not complete — do not claim otherwise
- Provider-backed payment exception resolution and live refund reconciliation; abandoned claims are held, not blindly retried. Historical grants without ledger metadata may need manual reconciliation. No automatic recurring charges for new customers.
- Direct private media replacement with versioning, permanent purge with backup and retention policy; current hide/restore is intentional safe removal.
- Large media (Telegram cloud retrieval limit), local Bot API/private media gateway, streaming capacity/DRM limitations, independent complete remote media backup.
- Independent website UPI QR checkout (not inside Telegram) and actual payment provider integration; no screenshot-only grants.
- Full Tamil transliteration, polished browser/device UI testing, some staff delegation/report controls, provider/model tests and catalogue metadata.
- Original studio inference/audio QA, long-form video rendering and external publishing validation; existing modules are partial.
## External setup required for release
1. Configure Oracle instance, HTTPS domain, private DB/media directory, offsite backup, server secrets, owner Telegram ID and distinct reviewer, bot token and public/authorized private channel memberships. No credentials in GitHub.
2. Verify actual distribution rights and import authorized existing media; no scraping private bots or unauthorized provider accounts.
3. Run CI, isolated staging migration/backup/restore and restart; confirm live Telegram media playback and expiry. Test with real permitted MP3/M4A/MP4 fixtures, range requests, hidden media, duplicate and permission boundaries.
4. Configure verified Stars prices; run authorized test checkout and refund with real Telegram provider, validate dual approval, wrong amount and duplicate protection, review exception handling, verify payments off until merchant chooses launch.
5. Configure original AI model endpoints only if hardware supports them; review Tamil narration and original rights before publishing. Official partner feeds/login are blocked until documented provider access is granted.
6. Merge only after latest CI and deployment review; no claim of live publishing until observed on actual server.

## Backup update
Independent backup of current Telegram audio/video assets is now supported by explicit `PRIVATE_BACKUP_REMOTE_ENABLED=true` when running private_backup.py against a separate filesystem. SHA-256 validated content-addressed blobs; failure prevents a complete snapshot claim. Restore verifies the remote blobs and copies them into a new isolated recovery directory. Existing metadata-only snapshots remain supported. Recovered bytes are not automatically re-uploaded or linked to a new bot; operator recovery of channel references and actual separate-volume scheduling remain required. Cloud getFile limits still apply. No live backup was performed.

## Episode correction update
Owner can replace an existing Telegram audio/video episode using a matching held import from the current dedicated private archive only, or restore a historical version after checksum verification. Original message and reference are preserved, no automatic physical deletion. New media is decoded/validated, duplicate checked and swapped transactionally; episode number and customer purchase history remain unchanged. Previous versions are included in newly created full vault backups. Existing playback may retain already buffered bytes; new requests retrieve the current version. Local-file replacements, common-archive/external-source replacement, purge and live verification remain pending.

## Consolidated candidate gate — 2026-12-11

- [x] Verified baseline branch and PR #2 shared head before making changes.
- [x] Preserve original Bot-copy- code and independent bot operation.
- [x] Transactional media dispatch, concurrent/restart protection and owner queue actions tested with synthetic data.
- [x] Owner Stars refund queue (default disabled) and mocked receipt reconciliation tested.
- [x] Synthetic Chromium plus real FFmpeg media tests and Python package audit completed.
- [x] Architecture, guides, rollback procedure and outstanding checklist recorded.
- [ ] Verify candidate Docker smoke on GitHub and record exact check SHA before release review.
- [ ] Run authorized Oracle ARM64 staging, full backup/restore and failback drill.
- [ ] Validate Telegram channels, signed WebView login, merchant checkout/refunds and configured model/marketing providers with genuine staging access.
- [ ] Receive explicit production approval before merge/deploy, public posting, live sales or agent-driven publishing.

See [project status](PROJECT_STATUS.md), [remaining work](TODO.md) and [test report](TEST_REPORT.md) for release evidence and known limits.

## Follow-up gates, 2026-12-12

- [x] Compare the PR head to the local checkout and other branch tips.
- [x] Test delayed retry after reopening SQLite, owner paging, payment audit, grant isolation and synthetic audiovisual output.
- [ ] Verify unchanged build recipe in CI, ARM64 staging runner and restoration on a private volume.
- [ ] Verify authorized Telegram delivery and revocation, Stars reconciliation and original Tamil model quality before enabling each service.
- [ ] Review unresolved scope in TODO.md before approving any deployment.

## Integrated candidate follow-up

- [x] Verified 9bdc5c1 baseline and preserved the independent bot.
- [x] Tested signed export to mocked archive, local large ranges, backup blob and revocation.
- [x] Tested 13-minute Tamil CPU speech with recovery, BGM and effects, plus real FFmpeg video and vertical clip.
- [x] Tested standalone website, Mini App, mock payment verification, role gates, refund and campaign uncertainty.
- [ ] Review GitHub checks at the exact PR tip and approve the release separately.
- [ ] Complete external staging tests listed in TODO.md. No live switches, merge or Oracle deployment until authorized.
