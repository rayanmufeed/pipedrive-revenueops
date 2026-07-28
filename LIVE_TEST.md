# Live Pipedrive acceptance test

Use a Pipedrive sandbox or disposable test records. Do not paste the token into a terminal, README, issue, screenshot, or chat.

## One-time setup

1. Run `python3 scripts/prepare_module.py`.
2. Run `python3 scripts/install_local.py`.
3. Run `railcall studio`.
4. Confirm **Modules** shows this module, **21 loaded**, **0 rejected**.
5. In **Connect → Pipedrive**, save `PIPEDRIVE_TOKEN`.

## Real API run

Use a unique suffix such as `RC-20260725-01`.

1. Run `pipedrive.search_people` with `{"term":"RC-20260725-01"}`. Confirm a read receipt.
2. Preview, approve, and execute `pipedrive.upsert_organization`:
   `{"name":"RailCall Test RC-20260725-01"}`.
3. Re-run the same payload. Confirm `action=unchanged` and `deduplicated=true`.
4. Preview, approve, and execute `pipedrive.upsert_person` with a disposable email and the returned organization ID.
5. Re-run the same payload. Confirm no duplicate person is created.
6. Preview, approve, and execute `pipedrive.create_deal` with the person/organization ID.
7. Re-run the same payload. Confirm the existing open deal is reused.
8. Run `pipedrive.get_deal`, then `pipedrive.update_deal` with:
   `{"deal_id":DEAL_ID,"changes":{"probability":72}}`.
9. Add a note to that deal.
10. Schedule an activity, re-run it to prove deduplication, then complete it twice to prove the second call is a no-op.
11. Run `pipedrive.list_deals` with the same organization ID.

## Evidence to retain

- One screenshot of the 21 loaded commands.
- One Airlock preview showing exact changed fields.
- One successful signed receipt.
- One deduplicated/no-op receipt.
- One failed validation receipt (for example an unsupported deal field).
- Pipedrive screenshots showing one person, one organization, one deal, one note, and one activity—not duplicates.

Remove the disposable test records after evidence is captured. Deletion is intentionally not included in this module because destructive actions are outside its contest scope.

## Live smoke test — 2026-07-28

Environment:

- RailCall Studio: `station-v0.30`
- Module: `mufeedcreative/pipedrive-revenueops`
- Module version: `1.1.0`
- Module status: `loaded`
- Registered commands: `21`
- Rejected modules: `0`

Command tested:

- Command: `pipedrive.list_pipelines`
- Inputs: `{"limit":5}`
- Mode: read-only
- Provider: Pipedrive

Observed result:

- `ok=true`
- `operation=list_pipelines`
- `count=1`
- Pipeline returned: `Sales pipeline` (`id=2`)
- `attempts=1`
- `next_cursor=null`
- No Pipedrive records were created, updated, or deleted.

Signed receipt:

`cmd/cmd_20260728T135236Z_pipedrive_list_pipelines_243a1094_executed_0001.json`

Independent receipt verification result: `PASS`.

This confirms the installed v1.1.0 module can complete the Studio-side Airlock preview, approval, execution, signed-receipt, and independent-verification path against the live Pipedrive API.
