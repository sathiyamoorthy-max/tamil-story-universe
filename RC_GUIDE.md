# Tamil Story Universe • PR #2 operator guide

Review candidate based on 9bdc5c1. No production release. Keep all external delivery, publishing and payment switches off during local review. Run staging with separate accounts, HTTPS hosts, test provider keys and private volumes.

## Authorized two-bot delivery

Keep the original bot, its token and its sessions independent. The main bot already accepts authorized channel updates, owner-private delivery and publisher-signed HTTPS feeds. Bots may not receive another bot's messages. For reliable batch handoff use authorized files exported independently by the original operator. The bridge does not read third-party histories. The original operator must actually supply files or invoke the exporter from their own delivery process.

### Private file gateway

For PR #2 use [isolated staging](ORACLE_STAGING.md) with bounded volatile daemon storage and shared playback cache. The external-daemon overlay below is a separate legacy option. It provides no daemon quota on its own.

- Cloud downloads retain the 20 MiB limit. For large media provision a dedicated [official Bot API server](https://github.com/tdlib/telegram-bot-api) with local mode, its own Telegram API ID/hash and persistent storage. Review the official cloud logout and migration procedure with a staging bot before switching. Do not run parallel pollers. No bot migration was performed.
- LOCAL_BOT_API_URL must be a private HTTPS origin with explicit port or trusted http://telegram-bot-api:8081 on an isolated Docker network. Loopback means the calling container. Redact request URLs and file paths. Never expose the daemon publicly.
- Set BOT_MEDIA_MOUNT and LOCAL_BOT_MEDIA_ROOT to the same dedicated absolute directory, e.g. /srv/tsu-bot-files. The API and the application must see identical paths. A direct child named for the configured bot token is supported. UID 10001 needs read and traverse access. Accepted subdirectories are music, audio, videos, documents and voice. Symlinks and nonregular files fail verification.
- Set SIGNED_EXPORT_MOUNT to the private export directory, empty if unused. Set COMPOSE_FILE=compose.yaml:compose.local.yaml in the deployment environment. The overlay provides read-only mounts, not the daemon or its private network. The API must also see the exports at /exports. Never give providers access to the API data volume.
- LOCAL_BOT_MAX_MB accepts 20–2000, default 512. Start small. The app stores at most 256 recent checksums per process using file identity, size and modification/change times. It streams HTTP ranges without loading entire local files into RAM. The first request may hash the whole file. Quota and monitor the daemon's actual disk cache independently. Verify download delays, seek latency, cold starts and FFmpeg timeouts on target hardware.

### Signed exporter

1. Configure a publisher channel ID and exact title aliases, record distribution rights, license the story and assign a verified managed dedicated archive. Use the existing owner panel. Prove posting permissions in staging.
2. Give each exporter only its BRIDGE_SIGNING_KEY of at least 32 random characters. On the worker supply BRIDGE_KEYS_JSON as a map of approved source IDs to secrets. Isolate provider write access and make the final delivery mount immutable to producers. Use an authenticated file transfer with media before manifests. BRIDGE_ROOT defaults in the sample to /exports. BRIDGE_ENABLED, AUTHORIZED_SOURCE_ENABLED and TELEGRAM_VAULT_ENABLED must be explicitly configured for staging.
3. On a trusted source host with lawful unprotected media, the following example prepares sequential files for a private handoff. It makes no Telegram request.

```sh
python delivery.py /exports -1001234567890 'அலை' 12 ep12.mp3 ep13.mp3 --confirm-unprotected-rights 'owned-series-record'
```

The HMAC covers source, alias, number, SHA-based filename, timestamp and rights declaration. Up to 100 sequential files per export. The worker accepts seven days of age and five minutes of forward clock skew. Move processed manifests into private retention storage. The worker never deletes them.

4. The worker checks mapping, permission, licence, pause, duplicate, media integrity and SHA before reserving the upload. It uses sendDocument with a local URI and content protection. A confirmed response enters the normal inbox for a second check and in-place indexing. Limit three successful sends per pass. An unknown result retains a durable reservation. **Do not resend.** Inspect the destination and compare message, format and SHA first. Bridge reservations require operator reconciliation. The existing owner copyMessage evidence workflow applies to its own reservation table only.
5. Back up the database, remote blobs, API data, original Studio, signed exports and consent records independently. Restored blobs do not create Telegram file IDs.

## Independent website

Use WEBSITE_HOST with a separate hostname, without scheme. Configure the reverse proxy to validate and forward Host, enforce HTTPS, limit request sizes and rate-limit OTP abuse. Empty host disables public website routing. Public title pages include licensed, unarchived stories with playback enabled and visible media.

For registration configure EMAIL_LOGIN_ENABLED, EMAIL_OTP_KEY (at least 32 characters), SMTP_HOST, SMTP_PORT, SMTP_FROM, SMTP_USERNAME and SMTP_PASSWORD. Enable WEB_SIGNUP_ENABLED only after SMTP testing. Telegram customers should link their email in Telegram first and use sign-in on the site. Registration creates a separate account after OTP verification. There is no automatic account merge. Web IDs occupy the next safe JS integer range above Telegram's 52-bit range. Staff actions require Telegram sessions.

For the independent website, read [manual UPI bank review and proof handling](MANUAL_UPI.md). Leave MANUAL_UPI_ENABLED, MANUAL_UPI_TESTED, WEB_RECONCILE_ENABLED, TRIALS_ENABLED and PROMOS_ENABLED disabled until separately authorized.

Keep WEB_CHECKOUT_ENABLED, WEB_PROVIDER_TESTED, LIVE_PAYMENTS_ENABLED and refund flags off. The web adapter targets [Razorpay Payment Links](https://razorpay.com/docs/api/payments/payment-links/). It needs merchant onboarding, RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET and a separate RAZORPAY_WEBHOOK_SECRET of at least 32 characters. Verify actual responses, short URL domains, hosted UPI availability and webhook delivery in an isolated test merchant account before setting any live flags. Subscribe to payment_link.paid and refund.processed.

Orders lock account, amount in paise, duration and scope. Both the paid link and captured payment must verify. Admin then distinct owner must approve. Each step fetches provider data. A signed refund, including a partial refund, conservatively revokes access for review and recalculates dependent passes. Check abandoned orders, disputes and missed webhooks manually with the provider. No screenshot, redirect or UTR grants access. INR totals represent activated web orders, not bank settlements.

### HTTP contract

Customer writes use JSON with X-Story-Action set to library except signed callbacks, Telegram login and existing endpoints with their own action. Session cookies are Secure and HttpOnly.

| Method and path | Purpose |
|---|---|
| GET / and /story/{id} | Public search with q and page, rendered title and description |
| POST /api/email/register/start and /finish | Email then challenge and code. Login follows the same shape |
| GET /web/library and /web/session | Protected player, plans, own web orders and checkout availability |
| GET /api/stories and /api/library | Shared catalogue and resume data |
| GET /listen/{id}/{n} and /watch/{id}/{n} | Authorized ranges with active access checks |
| POST /web/orders | Website session only. Fields story, plan and rupees |
| POST /web/events | Raw-body HMAC in X-Razorpay-Signature |
| POST /web/logout | End the session |
| GET or POST /api/admin/web-orders | Telegram reviewer list and approval by id |
| GET or POST /api/owner/business | Owner-only reporting, goals and campaign actions |

## Marketing

Use Audience and campaigns. Select an available story, optional episode, local schedule, channel, asset and rights reference. Review the bilingual caption and hashtags. The server deduplicates the same story, platform and payload per UTC day. Disable overlapping legacy promotional schedules. The worker rechecks availability at send time.

Keep CAMPAIGNS_ENABLED false and CAMPAIGN_TESTED empty. Enable a channel only after official authorization and isolated tests. The allowlist is comma-separated. Use only reviewed publicity assets.

| Channel | Required setup |
|---|---|
| telegram, main | Main token, posting permission and public @username in CAMPAIGN_TELEGRAM_CHANNEL or CAMPAIGN_MAIN_CHANNEL |
| facebook, instagram | META_GRAPH_VERSION, page/IG IDs and tokens, approved public JPEG on META_PUBLIC_ASSET_HOST for Instagram |
| wordpress | WORDPRESS_HOST supporting authorized REST bearer authentication and WORDPRESS_TOKEN |
| x | X_USER_TOKEN with post permission. Check service costs first |
| pinterest | PINTEREST_TOKEN, PINTEREST_BOARD and approved public JPEG |
| youtube, shorts | YOUTUBE_OAUTH_TOKEN with upload scope, private PROMO_VIDEO_ROOT and reviewed MP4 basename. Uploads remain private |

A pre-send hold can be retried after correction. An unconfirmed outbound attempt stays uncertain. Record the remote ID only after independently checking the account. Never repost on a timeout. Record the latest views and clicks from verified reports. Automated metric polling, token renewal and multipart upload recovery remain open. A private YouTube upload cannot guarantee Shorts classification.
