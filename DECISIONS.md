# Engineering decisions

- Use the verified PR #2 head as base and SQLite WAL as the entitlement authority. Reassess PostgreSQL after measured write contention or a requirement for independent multi-host writers.
- Telegram copy reservations are durable and never lease-expire. An unconfirmed copy may have happened, so a restart cannot assume the transfer is safe to repeat.
- Pause controls apply to Telegram intake. Signed publisher feed, Studio and marketing retain separate configuration gates. Archives and media are preserved when cancelling a queue entry.
- Record only provider-confirmed refunds, and request each Stars refund once. An uncertain receipt stays in the provider reconciliation queue. Live sales and refund issuance have separate master switches.
- Aggregate reviewed Stars sales by rolling approval-window cohort and subtract confirmed refunds from that cohort. Keep currency, settlements and historical orders without timestamps separate.
- Treat `STUDIO_ROOT` as a private, shared filesystem for local workers and catalogue. Keep AI model execution out of the ordinary web/bot runtime. Derive audio artifacts from the unchanged script and configured provider revision.
- Use operator-cleared references for covers, images, music and scenes. Require human listening, originality and licensing review before publishing. Existing Telegram channel setup remains explicit.

## 2026-12-12

Keep SQLite for one host. Persist retry deadlines in a side table to preserve existing inbox column order. Limit automatic retry to transient errors while the row remains queued. Keep uncertain external outcomes reserved. Display Stars directly until verified merchant settlement data exists. Use whole-word pronunciation rules without rewriting the source manuscript. Preserve manual subtitle review.

## 2026-12-12 • integration boundaries

Keep one SQLite grant authority. Separate the INR ledger, website host and provider callback from Stars. Choose a read-only mounted official Bot API directory for large files. Retain unresolved sends for human evidence to avoid duplicate publication. Use explicit character facts with expected previous values, separate manual voice consent and preview-only CPU speech. The model host is independent from the store. Count supervised production work per India day.
