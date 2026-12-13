# Integration review · 2026-12-12

**Release hold.** The following checks apply to this branch. A local source review and dependency scan do not establish infrastructure security.

- Telegram login signs the user ID and age. Session method, expiry, role and owner ID are checked server-side. Integration APIs, dealer edits, artwork publishing and the caption-bearing vault report require the owner. Linked email/SMS, report-only staff and customer sessions cannot use them. Website host isolation rejects administrative routes. Keep bot commands and callbacks in private authorized chats. Never authorize by display name, forwarded identity or a client-supplied role.
- The owner UI uses same-origin JSON with a custom action header. Session cookies are Secure, HttpOnly and SameSite. Keep proxy host validation, CSP, HTTPS, small request bodies and access-log redaction. Scope CDN, reverse-proxy and application logs to avoid Telegram tokens, Bot API file paths, challenge material, provider tokens, customer messages and bank evidence. Review external logs before real use.
- Customer cover images are decoded and re-encoded into bounded public JPEGs without the original metadata. Unlicensed, archived, inactive and empty stories do not serve them. Publish only separately approved artwork. Receipt screenshots remain on the private review path with retention and view checks.
- Re-check licences, edition and source approval at download and copy. Re-check dealer selection at index. Verify known digests, reserve conflicting slots transactionally and quarantine unknown outcomes. Automatic waiting-job recovery only covers pre-download cases. Signed input and sequence checks do not establish truthful provider metadata. Archive, revoke, notify and investigate independently when rights change.
- Playback rechecks grant scope, expiry, visibility, blocks and media identity on new requests and while streaming. Preview cannot bypass advance restrictions. Already sent bytes and screen capture cannot be revoked. Database and backup readers can access sensitive ledger and channel metadata. Protect the host and backup destinations accordingly.
- Upstream requests use fixed GitHub origins, bounded responses, redirect refusal and SHA references. No automatic code execution. Restrict the private read token, independent feed keys and optional policy verifier to the worker. Never give them to a provider, public website or client bot. Default shared Compose env files are unsuitable for these secrets. Use separate worker-only injection. Review deployment environment approvers before enabling a runner.
- SQLite backups require a verified off-host recovery plan. The optional GnuPG export was tested locally. Existing database and snapshot files still require filesystem access control and at-rest encryption. Keep the private key separate. Audit history in SQLite is mutable by host administrators. Independent tamper-evident logging and production alert delivery are outstanding.
- Strict pip-audit found no known vulnerability in the resolved Python set at review time. Dependencies use ranges. Pin and verify reviewed release images, packages, actions and model artefacts for a later production release. No independent penetration test, native host review or merchant compliance attestation has occurred.

# Shared Oracle staging • 2026-12-12

The [Termux procedure](termux_stage.sh) uses a private clone at a reviewed branch SHA, isolated project, new database slots and private configuration. It never reads other bots' environment files. The existing Docker administrator can still inspect secrets. Use only a fresh test bot and private channels. Host RAM and disk checks are a point-in-time safeguard. Observe production latency during every rehearsal. The staging application installer uses wheels and distro binaries. The owner must choose between the pinned third-party aiogram ARM64 package and an independently verified local ARM64 Bot API image. A matching manifest digest and executable version cannot attest to the build process.

The NGINX location is for a new test virtual host. Installation never edits or reloads NGINX. Protect configuration backups, avoid logging Telegram paths and verify the combined configuration separately. Stop staging on memory pressure, unclear archive delivery or identity failure. Do not restore over an active database. Follow [the current host procedure](ORACLE_STAGING.md).

# PR #2 media audit • 2026-12-12

**Release held.** [Evidence](TEST_REPORT.md) covers application quotas, concurrent fills and stream leases, authorization rechecks, independent mount boundaries, redacted alerts and reference-only restore. [Staging gates](ORACLE_STAGING.md) cover the outstanding risks.

- The permanent archive is private Telegram. Protect membership, tokens, posting rights and prior channels. A lost channel cannot be rebuilt from SQLite alone. Use only the dedicated staging bot. Keep live sales, refunds, publishing and migration off.
- The official daemon is a trusted local service with an independent volatile storage cap. Never expose its API or share its writable state. The host administrator and any compromised daemon can access local bytes and credentials. Application cleanup touches a separate private directory only. Current active streams can delay eviction, and the daemon can independently exhaust its own temporary space.
- Watch memory as well as disk. Verify the cache volumes, alert delivery and recovery on real ARM64 hardware. Monitor the worker externally. A single host or database failure can suppress its own alerts. Reinforce ingress limits and test cold-request concurrency before considering release.
- No live keys, bank receipt, Telegram transfer, permanent data migration or production host was used. Prior audit notes follow.

## Website proof handling • 2026-12-12

Manual orders require a website customer session. Staff review requires signed Telegram authentication and live review permission. The buyer cannot review their own order. The server accepts only bounded PNG/JPEG input, re-encodes the image, checks unique receipt digests and 12-digit UTRs, and checks the bank values entered by both reviewers. Confirmation remains a human attestation. A modified screenshot can have a different hash. Staff must independently verify the receiving statement.

Keep proof data, bank references, WAL and backup copies private. Purge completed image rows after 30 days using the worker. Enforce encrypted volumes, restricted backup retention, proxy upload limits and suppression of request bodies and UTR headers. See the [operator procedure](MANUAL_UPI.md) before any production use.

## 2026-12-12 targeted review

The original Bot-copy- bot.py was inspected read-only for media sharing, source synchronization and menu boundaries. The main service accepts authorized channel delivery or owner intake. No user session, upstream code or secret was transferred.

- Reject non-ASCII authentication hashes, ambiguous decoded field boundaries and out-of-range IDs. Existing signature, age and session checks still apply. Replay inside the login freshness window remains a risk if signed data leaks.
- Recheck payment roles under the same write lock as decisions. Log the actor, action and order without provider charges or credentials. Repeated identical admin confirmation creates no additional event. SQL audit history remains mutable to a database administrator.
- Reject HTTP redirects for signed-import transcription. Operators still need trusted private provider URLs and network isolation.
- Enforce the master Studio publishing switch in all release paths. Manual release still requires human listening when optional ASR is absent.
- Explicit container source permissions prevent a non-root startup failure from restrictive host modes. Keep credentials out of source and build context.

This targeted review does not certify the running host, third-party services, media codecs, model files, all historical commits or every code path.

# Security review — 2026-12-11

This is a source review and synthetic verification of PR #2. External security testing and account configuration are production gates.

| Area | What was reviewed or corrected | Live verification still needed |
|---|---|---|
| Telegram authentication | Bounded, strictly parsed, HMAC-verified init data, limited clock skew and current-session checks. Browser exercised signed fixture users, secure cookie behavior, CSRF action headers and owner/customer separation. | Signed Telegram mobile WebViews, HTTPS reverse proxy, secret rotation and replay/session policy. |
| Admin and browser | Staff actions require Telegram auth and server-side role checks. New routes use bounded inputs. CSP pins the inline Mini App script by hash and permits the official Telegram SDK. UI uses text nodes for dynamic content. | Confirm permitted WebView embedding and security headers through the production proxy. Test account recovery and privileged device changes. |
| Payments | Genuine long-poll receipt, exact order/user/prices, unique charges, distinct staff/owner, transaction-backed grants, refund request reservation and confirmed revocation. | Provider reconciliation for lost/held updates and full Stars merchant test. Stars reports are not payout or tax statements. |
| Intake and decoder | Original bot read-only. Approved sources and rights required; protected external sources held. Copy reservation prevents concurrent and repeat sends. Media types, paths, protocols, duration and hash checks are enforced. | Source and channel ACLs, large-file architecture, FFmpeg/OS CVEs, CPU/memory exhaustion under licensed concurrent streams, approved archive recovery. |
| Adapters | Studio responses bounded and redirects rejected. Signed publisher feed pins the configured HTTPS host and rejects redirects. Reviewed paths remain inside approved folders. | Provider DNS/private address policy and egress allowlisting for deployed endpoints, model provenance/permissions, provider host access and retention. |
| Storage | SQLite WAL and short write transactions. Daily backup uses separate temporary database and atomic local publication. Offsite backup can validate database and media digests. No customer archive IDs are returned by playback APIs. | Restore with real archived media and private volume. Access review, retention, backups of non-catalogue Studio assets, encryption and key recovery. |

The original Bot-copy- code includes user-session, clone, external interaction and download paths. The Main Bot integration uses newly isolated Bot API channel/owner intake and does not depend on those paths. No original repository files, credentials or sessions were propagated. If maintaining that original deployment separately, audit its access and secrets there.

`pip-audit --strict -r requirements.txt` reported zero known findings for the resolved Flask/Gunicorn dependency set. This did not cover FFmpeg, Linux packages, Telegram, model dependencies, checkpoints or hosted merchant systems. A scan of tracked candidate source for common Telegram token and private-key patterns found no matches. Maintain environment-only credentials and restrict the self-hosted runner to trusted maintainers.

### Local static checks

Parsed 122 Python files with the standard AST parser. No direct eval/exec calls or literal shell=True calls matched the check. Scanned tracked files plus the new test for Telegram bot-token structure, PEM private-key headers and classic GitHub personal-token patterns. No matches. This narrow check does not cover arbitrary secrets, dynamic calls or repository history.

## December 12 follow-up • targeted assessment

Local checks covered signed delivery, symlink rejection, file limits, data integrity, queue idempotency, host isolation, one-time codes, staff separation, provider amount mismatch, signature rejection, refund replay and consent revocation. The first-party web identity range is reserved separately. Telegram and Twilio transports reject redirects. Explicit provider allowlists and private file roots are deployment trust boundaries. Production approvals and external account changes were excluded.

Remaining risks and controls:

- Restrict volumes to isolated writers. The file-backed gateway assumes a trusted local API daemon and immutable exports. Enforce host quotas. A local administrator can change files, logs or consent records. Never log bot paths or allow shared unrelated directories.
- Require HTTPS and reject arbitrary Host headers at the proxy. Rate-limit registration and redemption. Link existing accounts before signup. Verify SMTP authentication, cookie behavior and OTP expiry in the actual webviews.
- Independently verify merchant account, amount fields, signature secret rotation and callback behavior under replay and outage. An unconfirmed hosted link needs manual review. Refund events fail closed on access. Dispute handling and missing events require reconciliation. Use a dedicated account.
- Require explicit rights review for public and generated media. No private exports in public asset directories. Confirm each remote scope, licence, approved voice and revocation process. An entered consent record is not proof of ownership.
- App dependency checks exclude optional model wheels, base image, native libraries and host. Secret pattern checks covered common Telegram, PEM and GitHub formats on tracked files only. No claim of exhaustive security or resistance to recording.
