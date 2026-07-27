# Security and trust model

- Authentication is API-token based. The token is read from RailCall’s local `pipedrive` vault entry only at execution time.
- Tokens are sent in Pipedrive’s official `x-api-token` header, never a URL or command payload.
- No handler returns, logs, writes, or places credentials in an artifact.
- External calls are restricted to the fixed HTTPS hosts `api.pipedrive.com`.
- Writes use RailCall’s exact-payload approval and single-use execution path.
- Deal changes are field-allowlisted. IDs, dates, times, currency, status, limits, and note targets receive additional semantic validation.
- Reads retry transient failures. Writes retry only explicit HTTP 429 refusals; ambiguous network failures stop and disclose that the outcome must be checked.
- Upserts and repeatable business actions use exact-match or state-aware deduplication.
- The Ed25519 `module.sig` binds the canonical manifest and exact handler bytes.

Report a vulnerability privately to the marketplace publisher before public disclosure. Do not include API tokens, customer data, or unredacted receipts.
