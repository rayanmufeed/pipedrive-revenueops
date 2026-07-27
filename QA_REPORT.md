# QA report — source build 1.0.0

Date: 2026-07-25

## Automated evidence

- JSON manifest parses successfully.
- Python sources compile successfully.
- 10 unique commands; 10 matching callable handlers.
- 30/30 automated tests pass.
- API token verified as header-only and absent from request URLs.
- Read-only 429 retry behavior verified.
- Ambiguous write-network failure verified as single-attempt, fail-loud behavior.
- Person, deal, and activity deduplication paths verified.
- Forbidden deal fields and ambiguous note targets fail before network access.
- Ephemeral Ed25519 signing verified with RailCall Station v0.27’s own `_verify_module_signature`.

## Required before publication

The automated suite does not replace the contest rule requiring a real API. Complete `LIVE_TEST.md` against a Pipedrive sandbox, retain the signed receipts and screenshots, then publish.

Expected final gate:

- Modules: 21 loaded, 0 rejected.
- Real read: successful.
- Five governed write categories: successful.
- Repeat calls: no duplicate person, organization, deal, or activity.
- Marketplace pre-publish review: passed.
