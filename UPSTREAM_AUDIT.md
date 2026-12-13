# Reference audit and update policy

Read-only review on 2026-12-12 for the private TSU project. Compared default branches, repository trees, application entry points, dependencies, storage, transport, queue behavior and available licensing evidence. No upstream checkout, import, external account login, session extraction or database transfer was required. No original repository was changed.

| Reference | Audited main SHA | SHA-256 of application entry | Findings and integration boundary |
|---|---|---|---|
| Bot-copy- | `1f2feee304ed7c6b01a8f6d48b903cf73880bd3f` | `d72be97f59f68eb6ea4d9d7eea8248d690fcf9900b88f5607461e01bc2e641fa` | Three files. Pyrogram-compatible fork, async SQLite, copy progress and rate handling. A separate client and credential lifecycle. Use approved publisher delivery only. |
| my-saver-bot | `39283f1a6440d2835e36f477977c720cf8f497a4` | `f90aa2efadaaab728bed2da524f3301f656a5966d9bec9ce6c98ca7b6debf3e8` | Three files. Entry includes version `2026.10.13-download-unblocked16` and matches build prefix `f90aa2efadaa`. Flask, Telegram client, checkpoint and temporary download logic, broad unpinned dependencies. No assertion about the currently running server binary. |
| Save-recricted-pro | `ff9b5bd9e32684e710cb423982f846236031d5da` | `ec56da696fe6fbdb08867922a18d6050fe7f2e35d893c35b6c6fe12bd80ca78f` | Private, nine files. Persistent queue, async DB, encrypted state, scheduling, Docker and recovery patterns are useful architectural references. Session and dependency isolation are essential. No source is vendored. |

No explicit project licence file was found in the three inspected trees. Access to read a repository does not establish redistribution, derivative-work or commercial use rights. Keep this audit and fingerprints within the private project. Obtain written reuse permission with licence scope, attribution and transitive dependency review before considering any code import. Obtain independent media and publication rights. Never use an API ID or hash as account authorization.

## Integration decision

| Option | Decision |
|---|---|
| Independent provider adapters | Preferred at the trust boundary. A provider can supply a signed export or approved channel event without sharing credentials. |
| Internal APIs | Use a fixed local contract and one worker. A live remote connector needs a provider-approved API, schema, revocation behavior, quotas and test identity. No arbitrary endpoint input. |
| Version-pinned dependencies | Appropriate for licensed, reviewed libraries. The three distinct Telegram client distributions share import names and have different runtimes. Do not install them together. |
| Git submodules | Excluded. Pull access and licensing would spread to the deployment host and CI. |
| Private mirrors | Excluded. Replicating private history creates another sensitive store. |
| Modular source reuse | Deferred pending licence and code review. Local queue, idempotency and ledger logic remain TSU-owned. |

The single TSU bot accepts authorized events, the existing worker checks new snapshots and verifies delivery, and the Mini App reads the same SQLite ledger. Only the official local Bot API and TSU worker handle staging media. A label such as Save Pro names the approved delivery method. It provides no access to another bot's chats, account or protected history.

## Operator procedure

1. Defaults are off. Before enabling, use one isolated worker, dedicated GitHub fine-grained read-only access limited to the private reference repository and private secret injection for `UPSTREAM_PRIVATE_READ_TOKEN`. Never put the token into an owner form, Docker build, catalogue, shared client env file, PR or support message. Public references receive no private token. The shared lightweight staging profile disables automated upstream traffic.
2. Set `UPSTREAM_WATCH_ENABLED=true` for a separately approved environment. The worker checks at most one due main head per cycle and normally polls each daily. The dashboard shows observed and accepted references, fingerprints, status and recent candidates. A manual check queues a due check with a five-minute floor. Authentication or inaccessible repository failures stop checks for that reference. Other failures back off up to four attempts. Correct authorization before resuming.
3. SHA-pinned tree comparison classifies dependency, migration, permission, special-file, licence, entry and unknown changes. Requests have fixed origins, redirect refusal, time and size limits. The entry file stays in memory and its Git blob ID is verified before recording SHA-256. Summaries store counts and categories. Commit messages, raw source and credential-bearing dependency URLs are excluded. Missing licence keeps all source reuse blocked.
4. A changed executable, dependency, migration or permission always requires review. Check release notes, provider contract and security implications outside the runtime. If the contract changes, implement an independently reviewed TSU adapter change on the existing branch. Run GitHub regression, encrypted restore, ARM64 wheel resolution, isolated smoke, genuine staging and rights review on the exact SHA. Tests never execute arbitrary upstream code.
5. Only a documentation-only reference marker can move automatically. A trusted external approval process must sign a policy for the exact observed upstream `sha`, `repo`, `build`, `previous`, `adapter_sha` matching `TSU_TESTED_SHA`, `action=reference-only`, expiry within seven days and literal `true` for `owner_approved`, `ci_passed`, `staging_passed` and `security_reviewed`. Use canonical HMAC-SHA256 as in the [snapshot contract](DEALER_GUIDE.md) with an independent `REFERENCE_APPROVAL_KEY`. Supply policies keyed by repository in `REFERENCE_APPROVALS_JSON`. Keep signing authority outside customer services. No signer, token, approval, test attestation or deployment authorization is provisioned here. HMAC depends on trusted worker secret handling. It is not independent proof of CI results.
6. A failed check leaves the last accepted reference untouched. A successful marker update retains the previous reference for owner rollback. An approval cannot be replayed to restore a rolled-back candidate. This policy never installs code. GitHub integration PR generation, vendor release-note interpretation and automatic live adapter upgrades remain unavailable without licensed providers, a trusted CI attestation path and approval policy.

## Release boundary

GitHub tests and Docker smoke run for pushes and PRs. The production job additionally requires push to main, `TSU_PRODUCTION_ENABLED=true` and two separate exact commit markers, `TSU_STAGED_SHA` and `TSU_APPROVED_SHA`, with the approved-production environment. Configure required environment reviewers and protected variables before any future activation. The update script refuses absent or mismatched SHAs. Keep the runner and all three release gates disabled. Never register an untrusted PR runner on Oracle.

[Staging](ORACLE_STAGING.md) checks the reviewed branch SHA, prepares a separate image, backs up the old SQLite database, and restores into a fresh slot. A failed update before poller startup attempts to return to the old verified release. After poller startup becomes possible, a failure stops staging and requires reconciliation before restart. This prevents blind replay of payments, notifications or deliveries. No production cutover or production rollback has been rehearsed.
