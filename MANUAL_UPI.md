# Manual UPI on the independent website

Release remains on hold. Telegram customer checkout uses Stars only. The Telegram staff panel reviews website orders. The website never sends bank credentials to a provider. **A screenshot, UTR or QR scan cannot establish settlement.** Two people must independently check the receiving bank account. No OCR, automatic bank lookup or transfer is performed by this workflow.

## Configuration and readiness

1. Keep `MANUAL_UPI_ENABLED=false` and `MANUAL_UPI_TESTED=false` for ordinary development. Use temporary synthetic settings in the test runner. Keep live switches off until a separate rollout is approved.
2. Prepare distinct HTTPS website and Mini App hosts. Set `WEBSITE_HOST` to the website hostname, use host-only cookies, reject unrecognised hosts at the proxy, and verify first-party email or linked phone login. The reviewer dashboard requires signed Telegram sessions with `OWNER_TELEGRAM_ID` and at least one other account with review permission. Never share logins.
3. Provision the receiving merchant handle in `UPI_PAYEE_VPA` and its display name in `UPI_PAYEE_NAME` outside Git. Bank account numbers, PINs, OTPs and credentials do not belong in these fields. Preflight reports a configuration boolean. It cannot validate ownership. Set up licensed playable stories, enable the relevant sale plans and verify their actual INR prices.
4. Before launch, get bank and compliance approval, test the exact QR with the intended UPI apps and receiving bank, and confirm that the order reference survives payment. If the bank cannot show a matching reference, keep the order held. Check real failure, late credit, duplicate, chargeback and refund procedures.
5. When separately authorized, both manual switches, current reviewers and the owner payment switch are required to issue a QR or approve credit. The Stars and Razorpay server switches remain independent. The owner pause stops new payment requests and approvals. Existing proof submissions and refund recording remain possible.

## Order lifecycle

| Event | Effect |
|---|---|
| Website customer chooses a series plan | Server locks account, story, INR paise, duration, payee and a random order ID. One unresolved web order per account and story. Limit five new orders per hour per account. |
| QR displayed | Locally encoded UPI URI includes the amount, INR currency, receiving handle, name and order reference. It is available only to the buyer for 30 minutes. A saved QR can still be scanned elsewhere. Rotating the receiving handle disables re-display of old codes. |
| Buyer uploads proof | Send the original order's 12 ASCII digit bank reference and a PNG/JPEG up to 2 MiB within 24 hours. Accepted images have sides from 120 to 5,000 pixels and at most eight megapixels. The server decodes a single frame and stores a resized JPEG without metadata. The current UTR and normalized image digest must be unique. |
| Admin opens the image | Match the screenshot, payee, amount, UTR and order reference to the receiving bank's settled credit. Enter the bank values independently, confirm, then select **Verify bank credit**. The order remains locked. |
| Owner checks independently | Open the same evidence, repeat the check against the bank and use **Approve and activate**. Current permissions and rights are rechecked in a write transaction. Revoking the admin role clears pending first approvals. One unique grant is recorded in the shared renewal ledger for finite passes. |
| Evidence is incomplete | Hold with a reason. The owner may reopen for fresh review or request corrected evidence from the original buyer. Corrections have a fresh 24-hour submission period and never issue another QR. After expiry the worker holds a missing correction. Use the closed list to request evidence for a late payment. Never tell the buyer to pay again. |
| Refund | Resolve funds through the bank first. Only the owner can record a completed full refund with its distinct 12-digit reference, amount and order ID. This revokes the grant, recalculates later affected passes and removes the order from approved revenue. For partial refunds or disputes, restrict playback as appropriate and reconcile manually. |

The dashboard uses India calendar days and the current month for INR. It separates manual and hosted orders. Approved amounts are operational totals. Compare them with the bank statement for actual settlement. Telegram Stars stay in their own reports. Free trials and promotional gifts do not add sales.

## Data and recovery

- The website accepts raw image bytes only at `POST /web/upi/<id>/proof`. Allow at most 2 MiB there. Preserve the default 16 KiB JSON limit elsewhere. Forward the action header and `X-Order-UTR` without logging their values. Never log request bodies, signed cookies, bank details or proof images. Rate-limit login, QR and upload paths.
- Only authorized Telegram reviewers can retrieve pending proof by a separate audited POST. Proof is served with no-store and a fixed JPEG MIME type. Customer history shows the last four UTR digits. The application cannot detect every altered image, invented bank assertion or collusion.
- Protect SQLite, WAL and backups with restricted permissions, encryption at rest and a reviewed retention policy. The worker removes image rows 30 days after activation, rejection or recorded refund. Corrections replace the prior image. Unresolved cases need regular review. Removing a row does not securely erase previous backups or free pages. References, digests and audit records remain for reconciliation.
- Back up the database and exercise a separate restore before rollout. Initialization preserves series prices, grants and renewal dependencies during the yearly-plan migration. Do not roll an old binary against a database accepting new order types. Preserve subsequent transaction records for reconciliation before any rollback.
- Razorpay remains optional. **Check provider status** can recover a lost link by exact reference, confirm a zero-paid closed link, fetch a missed paid event or identify a refund. `WEB_RECONCILE_ENABLED` opts the worker into one eligible hosted order per tick after five minutes and at most once per hour per order. Missing or ambiguous links stay unresolved. No automatic grant. Keep the signed webhook and merchant reconciliation procedure.

Run `python -m unittest -v test_manual_upi test_channels test_rewards` and `python tests/upi_smoke.py` with the dependencies in [the verification report](TEST_REPORT.md). Never use genuine customer receipts as fixtures.
