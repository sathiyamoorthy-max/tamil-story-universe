# Integration architecture · 2026-12-12

| Boundary | Contract and recovery |
|---|---|
| Identity | Signed Telegram user ID, unique email link or website identity, shared SQLite grants. Staff roles do not include owner integration access. |
| Acquisition | Independent approved channel posts, owner file intake or signed offline media exports. `dealers.py` records monthly source rights, confirmed provider IDs, editions, atomic sparse snapshots and source checkpoints. [Guide](DEALER_GUIDE.md). |
| Scheduling | `worker.py` runs existing bounded tasks. Metadata can wake pre-download waits. `telegram_inbox` and exclusive copy reservations remain the delivery queue. The worker never opens third-party user sessions. |
| Media | Validate source, caption, hash, format and decode. Check rights again before delivery and index after confirmation only. Telegram private storage holds originals. Oracle stores references, business records and bounded scratch. |
| Customer | `media_passes.py` adds scoped quotes, release windows and grant-scope mapping on the same orders, grants and refund ledger. Legacy all-story and combo access stays regular. The same playback predicate protects ranges, progress, adjacent media and preview restrictions. |
| Business | Separate verified website INR and Telegram Stars. Grant or revoke courtesy passes by unique reference. The owner sees payment review, customer grant holders, method totals, expenses, episodes and campaign history. |
| Creative | The optional Studio maintains versioned chapters, consent, protected canon, reviewed assets and bounded jobs separately. No inference worker on the default staging host. |
| Updates | `upstream_watch.py` monitors reference metadata. GitHub tests TSU code. Stage a reviewed SHA in a fresh slot and reconcile unknown outcomes before rollback. [Policy and rejected alternatives](UPSTREAM_AUDIT.md). |

All added tables are additive. New media grants use a distinct scope in the existing ledger to keep refund dependencies within that scope. No destructive catalogue migration, raw provider application merge or secondary purchasing database was introduced. [Coverage and remaining gaps](ACCEPTANCE.md).

# Tamil Story Universe architecture

## Services and data ownership

| Service | Responsibility | Durable state |
|---|---|---|
| `bot.py` | Main Bot long polling, native menus, genuine Stars events, authorized channel posts | Customer, catalogue, intake and commerce tables in `STORY_DB` |
| `app.py` | Telegram Mini App, user sessions, protected audio/video, permission-gated owner controls | Same SQLite store and immutable local assets |
| `worker.py` | Approved intake, reconciliation queues, configured notices, local backup and health heartbeat | Same SQLite store, private volume |
| `studio.py` | Original drafts, continuity, voice chunks, QA and private release workflow | `STUDIO_ROOT` and shared catalogue on publication |
| `studio_image.py` and `studio_video.py` | Optional artwork adapter and local FFmpeg export | Rights-cleared assets and render receipts under `STUDIO_ROOT` |

Flask and Telegram use the same entitlement rules in `store.allowed`, with `playback_access.access_state` providing expiry information. Episode visibility, previews, rights and account blocks apply on the server. The catalogue batches entitlement, profile, preview and package reads using indexed SQLite tables. Media responses and owner APIs require a current application session. Staff write controls require signed Telegram authentication and the relevant role. Bot payments and receipt-driven refund reconciliation use the same database.

Original Bot-copy- was inspected read-only at `1f2feee304ed7c6b01a8f6d48b903cf73880bd3f`. It remains an independent operation. The Main Bot accepts explicitly authorized channel posts or unprotected owner submissions. There is no shared customer database with the original bot, no user session bridging and no access to historical dealer messages. The Main Bot can consume a signed publisher manifest as a separate opt-in source. See [owner intake](OWNER_MEDIA_INTAKE.md).

## Episode storage

An approved Telegram event is recorded once by `(chat, message)` and resolves to an exact story, episode and format. Media detection and decoding run before a short `BEGIN IMMEDIATE` transaction. At dispatch, active rights, route and pause settings are checked again. SQL uniqueness reserves the episode, Telegram file identity, SHA-256 and audio PCM fingerprint. Telegram runs outside the transaction. Confirmation indexes the episode and releases the reservation together. An interrupted, rejected or uncertain copy stays held for archive reconciliation. The owner may confirm a separate Bot API archive post only after destination, episode, format and media digests match the reservation. The SQLite lock coordinates processes sharing one host and database, including local signed imports and replacement checks.

Telegram assets stay in the owned common or dedicated private channel. Existing historical mappings are retained for playback. Telegram cloud retrieval is capped at 20 MiB in the application and media is buffered in memory per request. Signed local publisher imports and manually reviewed Studio publication use the private, content-addressed local MP3 store. Audio and video numbering is separate. Local and remote bytes plus metadata require an independent backup for full recovery.

## Studio and publishing

The web dashboard creates an original draft with an immutable episode identifier, script and story bible. A separate state authorizes narration. The same-host Studio worker locks each episode, verifies stable render settings and reuses complete PCM chunks. It records continuity, duplicate and transcript QA outputs. Reviewed artifact hashes seal the release, and existing archive/licensing choices remain authoritative. Optional artwork and video export stay private. See [Studio](AI_STUDIO_GUIDE.md).

## Independent website design

The website accepts first-party accounts and previously linked email or phone identities on a distinct host. Its library uses the same catalogue, visibility and access checks. The website cannot invoke Telegram checkout, staff routes or owner routes. The Mini App does not offer external payment links to buyers.

Both hosted payment links and [manual UPI](MANUAL_UPI.md) reserve a quote in `web_orders`. Hosted orders use provider verification. Manual orders have separate `upi_orders`, `upi_images` and audited `upi_views` records. The owner transaction creates a unique grant and updates the rolling renewal graph. Corrections reset prior verification. Signed provider refunds and owner-recorded completed UPI refunds revoke only the associated grant and recalculate dependent passes.

Price proposals are replaceable drafts with unique IDs. An outdated decision cannot publish a replacement proposal. The existing promo digest and claim tables enforce single-use gift codes. Trial offers and claims are independent from paid orders.

See [deployment](DEPLOYMENT.md), [security review](SECURITY_AUDIT.md) and [remaining work](TODO.md).

## Recovery and reporting changes, 2026-12-12

SQLite remains the authority. Each worker reads up to five due rows using the existing state index. The additive `intake_backoff` table uses the inbox composite key. A short immediate transaction checks queue state and due time. The reservation transaction repeats this check before external copying. Multiple workers can still download the same file, but only a reserved worker may issue the copy. Changing state away from queued or paused clears the timer via a trigger. No payment data is migrated.

The owner queue uses descending rowid keyset pagination for live browsing. Restart from newest after database maintenance. Sales are computed from reviewed activation cohorts joined to refunds. The inbox groups unrevoked grants by customer and exact scope for expiry planning. A combo and an individual pass are different scopes. This count does not predict unique churn.

## December 12 additions

The main process accepts Telegram updates through a single official endpoint. The independent signed bridge exports bytes and a signed filename to a provider drop. The worker checks both, takes a SQLite reservation and posts to the protected dedicated archive. Returned identifiers enter the shared Telegram inbox. The temporary API media path is never returned to customers. SHA metadata is bounded in process. Storage capacity belongs to the dedicated daemon.

Two host views share the same Flask service. A website-only email ID is allocated above Telegram's 52-bit range. Separate web_orders and web_refunds tables track INR. Provider verification and two roles activate the same grants and renewal ledger used by the Telegram customer. The website cannot use Telegram checkout or staff endpoints. A campaign job reserves the external attempt before network I/O, preserving uncertainty after crash.

Studio workers use job directory locks and immutable approvals. Original chapters carry a structured snapshot and consent fingerprint. Private image and video jobs share the episode lock. Cached shots reuse a SHA-checked segment. The separate usage database limits distinct jobs across local workers. See [operator setup](RC_GUIDE.md) and [models](MODEL_REVIEW.md).
