# Tamil Story Universe V1
Initial domain prototype, not a production service.
- Story-specific and all-library entitlements with expiry and revocation.
- Catalogue entries remain unavailable until distribution rights and assets are verified.
- Trusted manifest checks reject mismatched story IDs, episode numbers and file digests. Full audio decoding, fingerprinting and transcript QA are pending.
- Next: PostgreSQL persistence, authenticated Telegram Mini App, server-side entitlement checks, Telegram Stars payment handling, private streaming, authorized source adapters, rewards, support and Oracle deployment.
- Pocket FM account integration requires documented authorized authentication; never collect third-party OTPs or passwords.
- Pricing: single monthly human story INR 30, single AI lifetime INR 40. Completed stories per catalogue. Other packages not priced yet.
- No live sales, downloads, source scraping or deployment enabled.
Run: python -m unittest -v
