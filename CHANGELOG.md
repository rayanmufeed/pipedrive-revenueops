# Changelog

## 1.1.0 — 2026-07-28

- Expanded the module from 10 to 21 governed Pipedrive commands.
- Added pipeline and stage discovery.
- Added deal, person, and organization field discovery.
- Added Leads Inbox listing, retrieval, creation, and governed updates.
- Added governed bulk upserts for people and organizations.
- Limited each bulk operation to 25 records with independent per-record results.
- Added partial-failure reporting so one invalid record does not stop the batch.
- Preserved approval-gated writes, header-only credentials, and no automatic write retries.
- Expanded the automated test suite from 13 to 30 tests, all passing.

## 1.0.1 — Contest review improvements

- Added a public `tests_url` linking to the complete GitHub test suite.
- Added practical usage examples for all 10 commands.
- Updated the homepage to the public GitHub repository.
- Enforced integer JSON encoding for deal probability values.
- Verified all 13 automated tests pass.

## 1.0.0 — 2026-07-25

- Initial contest release.
- Ten Pipedrive commands across people, organizations, deals, notes, and activities.
- Exact-match upserts and state-aware deduplication.
- Bounded rate-limit handling and secret-safe errors.
- Local Ed25519 signing and verification helpers.
