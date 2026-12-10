# P0–P4 master backlog (41 requirements)
Status: Implemented = code exists, not live verified; Partial = further development needed; Blocked = external setup/permission; Pending = not implemented.

## P0
- Blocked: Pocket FM authorized API integration
- Blocked: Pocket FM mobile/email official account login
- Partial: All Tamil stories automatic discovery (trusted local feed)
- Partial: Complete AI & human catalogue (110 initial unique names; spelling/variants unverified)
- Partial: Automatic new episode source sync (trusted inbox)
- Pending: AI wrong-story and episode semantic detection
- Partial: Audio fingerprint (decoded PCM hash, no fuzzy matching)
- Partial: Missing episode detection (expected list API), automatic recovery requires provider

## P1
- Pending: Own mobile OTP/email login
- Partial: Advanced streaming protection/DRM (session-gated HTTP, no DRM)
- Partial: Device/session limit (optional single login)
- Pending: Calendar-month subscription (currently 30 days)
- Pending: Automatic subscription renewal
- Blocked: Live payment/refund test
- Pending: Secure Telegram channel access (Mini App playback exists)

## P2
- Partial: Coin redemption/wallet (nonredeemable check-in points)
- Partial: Referral rewards/payout (attribution only)
- Pending: Promo codes and combo offers
- Pending: AI recommendations
- Pending: Automatic new episode notifications
- Partial: Admin dashboard (authenticated reports/queue API, CLI)
- Pending: AI customer support
- Pending: Instagram/Facebook marketing (Telegram only)

## P3
- Implemented: Continue listening
- Implemented: Sleep timer (30 min)
- Implemented: Playback speed control
- Implemented: Favourite stories
- Implemented: Listening history API
- Implemented: Story request system
- Pending: Automatic genre classification
- Partial: Author/studio metadata search, no dedicated profile pages
- Partial: Trending stories API, no frontend rankings

## P4
- Blocked: Oracle live deployment
- Blocked: Domain/HTTPS configuration
- Blocked: Telegram bot token setup
- Blocked: Public/main channel integration
- Blocked: Automatic GitHub deployment live test
- Partial: Audio storage and backup (local media, database backup; offsite media backup pending)
- Partial: Automatic error recovery testing
- Partial: Security/load testing (CI functional tests only)
- Blocked: End-to-end real customer purchase

No live commerce is authorized by this checklist. No Pocket FM credential collection, scraping, or unauthorized access. 
