# Pipedrive RevenueOps Airlock

A signed RailCall module for the daily CRM actions a small RevenueOps team actually uses. Reads execute directly; every write follows RailCall’s preview → explicit approval → execute → signed receipt loop.

## Install in under 10 minutes

Requirements: RailCall Station v0.27+, Python 3, and a Pipedrive sandbox or test account.

Marketplace install:

```bash
railcall market install mufeedcreative/pipedrive-revenueops
railcall studio
```

Source install:

```bash
python3 scripts/prepare_module.py
python3 scripts/install_local.py
railcall studio
```

In Studio, open **Connect → Pipedrive**, paste your `PIPEDRIVE_TOKEN`, and save. The token remains in RailCall’s owner-only local vault; it is never accepted as a command input, placed in a URL, stored in a receipt, or written by this module.

Run `pipedrive.search_people` first. This is a real read-only API call and the safest credential check. Current RailCall v0.27 may label the Connect-tab Pipedrive test as `key_present` because its built-in live probe is not wired; the module does not pretend otherwise.

## Commands

| Read | Governed write |
|---|---|
| `search_people` | `upsert_person` |
| `list_deals` | `upsert_organization` |
| `get_deal` | `create_deal` |
|  | `update_deal` |
|  | `add_note` |
|  | `schedule_activity` |
|  | `complete_activity` |

Person and organization upserts use exact matching. Deal creation requires a person or organization and reuses an exact open match. Activity scheduling reuses an identical open activity. Completing an already-complete activity is a no-op. Reads retry bounded 429/502/503/504 responses; writes retry only explicit 429 refusals. Ambiguous write-network failures stop with an “outcome unknown” error and tell the operator to verify Pipedrive before retrying.

## v1.1.0 additions

Version 1.1.0 expands the module to **21 governed commands** with **30 automated tests, all passing**.

- `pipedrive.bulk_upsert_people` — Process up to 25 people with independent results.
- `pipedrive.bulk_upsert_organizations` — Process up to 25 organizations with independent results.
- `pipedrive.list_pipelines` — Discover available sales pipelines.
- `pipedrive.list_stages` — Discover stages, optionally filtered by pipeline.
- `pipedrive.list_deal_fields` — Discover deal and Lead custom fields.
- `pipedrive.list_person_fields` — Discover person custom fields.
- `pipedrive.list_organization_fields` — Discover organization custom fields.
- `pipedrive.list_leads` — List Leads Inbox records.
- `pipedrive.get_lead` — Retrieve one Lead by UUID.
- `pipedrive.create_lead` — Create an approval-gated Lead.
- `pipedrive.update_lead` — Update allowlisted Lead fields safely.

## Publish

After the live checklist in `LIVE_TEST.md` passes:

```bash
railcall market publish . --type=module --category=Revenue --price=0 --description=DESCRIPTION.md
```

`prepare_module.py` signs with `~/.railcall/marketplace_publisher.json` and prints no private seed. `module.sig` covers canonical `module.json` plus the exact handler bytes.

Pipedrive API: [official reference](https://developers.pipedrive.com/docs/api/v1). RailCall contest tag: `contest:2026Q3`.
