Pipedrive RevenueOps Airlock gives small sales teams 21 governed CRM commands without blind writes.

Use it to search and upsert people and organizations; discover pipelines, stages, and custom fields; list, inspect, create, and update deals; work with the Leads Inbox; attach notes; schedule and complete activities; and run governed bulk upserts for up to 25 records per batch.

Every consequential write crosses RailCall’s preview → approve → execute → signed receipt airlock. Credentials stay in RailCall’s local 0600 vault and are sent only in Pipedrive’s official x-api-token header.

Exact-match upserts, deal and activity deduplication, bounded 429 retries, allowlisted updates, strict input validation, per-record bulk results, partial-failure reporting, and honest outcome-unknown network errors reduce duplicate or silent writes.

Version 1.1.0 includes 21 governed Pipedrive commands, 30 passing automated tests, local signing and verification helpers, and a verified live Studio-side smoke test against the Pipedrive API with an independently validated signed receipt.

contest:2026Q3

Full test suite: see tests_url in module.json.
