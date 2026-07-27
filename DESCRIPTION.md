Pipedrive RevenueOps Airlock gives small sales teams ten production-grade CRM actions without blind writes.

Use it to search people, upsert contacts and organizations, list or inspect deals, create or update deals, attach notes, schedule follow-ups, and complete activities. Every mutation crosses RailCall’s preview → approve → execute → signed receipt airlock.

Trust is part of the implementation: the API token stays in RailCall’s local 0600 vault and is sent only in Pipedrive’s official `x-api-token` header. Exact-match upserts, deal/activity deduplication, bounded 429 retries, allowlisted update fields, strict input checks, and honest “outcome unknown” network errors reduce duplicate or silent writes.

Includes 21 governed Pipedrive commands, source tests, local signing and verification helpers, a live sandbox checklist, and a concise installation path.

contest:2026Q3

Full test suite: see `tests_url` in `module.json` — 30 automated tests, all passing.

## Usage examples

### 1. Search Pipedrive people - `pipedrive.search_people`

```json
{
  "term": "jane@example.com",
  "limit": 10
}
```

### 2. Create or update a person - `pipedrive.upsert_person`

```json
{
  "email": "jane@example.com",
  "name": "Jane Smith",
  "phone": "+1 555 0100"
}
```

### 3. Create or update an organization - `pipedrive.upsert_organization`

```json
{
  "name": "Acme Corporation",
  "address": "100 Market Street, San Francisco"
}
```

### 4. List Pipedrive deals - `pipedrive.list_deals`

```json
{
  "status": "open",
  "limit": 25
}
```

### 5. Get a Pipedrive deal - `pipedrive.get_deal`

```json
{
  "deal_id": 1042
}
```

### 6. Create a deduplicated deal - `pipedrive.create_deal`

```json
{
  "title": "Acme annual renewal",
  "organization_id": 204,
  "value": 12500,
  "currency": "USD",
  "expected_close_date": "2026-09-15"
}
```

### 7. Update allowlisted deal fields - `pipedrive.update_deal`

```json
{
  "deal_id": 1042,
  "changes": {
    "title": "Acme annual renewal - revised",
    "value": 14000
  }
}
```

### 8. Attach a note - `pipedrive.add_note`

```json
{
  "content": "Customer approved the revised commercial terms.",
  "deal_id": 1042
}
```

### 9. Schedule a deduplicated activity - `pipedrive.schedule_activity`

```json
{
  "subject": "Renewal follow-up call",
  "type": "call",
  "due_date": "2026-09-10",
  "due_time": "14:30",
  "deal_id": 1042
}
```

### 10. Complete an activity once - `pipedrive.complete_activity`

```json
{
  "activity_id": 508
}
```

## v1.1.0 capabilities

- 21 governed Pipedrive commands.
- Pipeline and stage discovery.
- Deal, person, and organization field discovery.
- Leads Inbox read and approval-gated write operations.
- Bulk people and organization upserts, limited to 25 records per batch.
- Independent per-record results and partial-failure reporting.
- 30 automated tests, all passing.
- Vault-resolved, header-only credentials.
- Preview-first approval and signed receipts for consequential writes.

## v1.1.0 discovery and Leads read examples

### `pipedrive.list_pipelines`

```json
{"limit": 100}
```

### `pipedrive.list_stages`

```json
{"pipeline_id": 1, "limit": 100}
```

### `pipedrive.list_deal_fields`

```json
{"limit": 100}
```

### `pipedrive.list_person_fields`

```json
{"limit": 100}
```

### `pipedrive.list_organization_fields`

```json
{"limit": 100}
```

### `pipedrive.list_leads`

```json
{"limit": 50, "start": 0, "owner_id": 4}
```

### `pipedrive.get_lead`

```json
{"lead_id": "a0b1c2d3-e4f5-4678-9abc-def012345678"}
```

### `pipedrive.create_lead`

```json
{"title": "Northstar Expansion", "person_id": 5, "value": {"amount": 1200, "currency": "USD"}}
```

### `pipedrive.update_lead`

```json
{"lead_id": "a0b1c2d3-e4f5-4678-9abc-def012345678", "changes": {"title": "Northstar Expansion - Qualified"}}
```

### `pipedrive.bulk_upsert_people`

```json
{"items": [{"name": "Maya Chen", "email": "maya@example.com"}, {"name": "Omar Ali", "email": "omar@example.com"}]}
```

### `pipedrive.bulk_upsert_organizations`

```json
{"items": [{"name": "Northstar Logistics"}, {"name": "Summit Systems"}]}
```
