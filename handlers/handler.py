"""RailCall Pipedrive RevenueOps module.

All credentials are read at execution time from RailCall's local 0600 vault.
The module never accepts, returns, logs, or persists a Pipedrive token.
"""

import datetime as _dt
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request


_H = __rc_helpers__
_V2 = "https://api.pipedrive.com/api/v2"
_V1 = "https://api.pipedrive.com/v1"
_USER_AGENT = "RailCall-Pipedrive-RevenueOps/1.0"
_RETRY_CODES = {429, 502, 503, 504}
_MAX_ATTEMPTS = 3


class PipedriveError(RuntimeError):
    """An operator-readable error that never includes credentials."""


def _clean_text(value, field, maximum=500):
    value = str(value or "").strip()
    if not value:
        raise PipedriveError(f"{field} must not be empty")
    if len(value) > maximum:
        raise PipedriveError(f"{field} exceeds {maximum} characters")
    return value


def _optional_text(value, field, maximum=500):
    if value in (None, ""):
        return None
    return _clean_text(value, field, maximum)


def _positive_id(value, field):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise PipedriveError(f"{field} must be a positive integer")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise PipedriveError(f"{field} must be a positive integer")
    if number <= 0 or float(value) != number:
        raise PipedriveError(f"{field} must be a positive integer")
    return number


def _limit(value, default=50, maximum=100):
    if value in (None, ""):
        return default
    number = _positive_id(value, "limit")
    if number > maximum:
        raise PipedriveError(f"limit must be between 1 and {maximum}")
    return number


def _date(value, field="date"):
    text = _clean_text(value, field, 10)
    try:
        _dt.date.fromisoformat(text)
    except ValueError:
        raise PipedriveError(f"{field} must use YYYY-MM-DD")
    return text


def _rfc3339(value, field):
    text = _clean_text(value, field, 40)
    try:
        _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise PipedriveError(f"{field} must be an RFC3339 timestamp")
    return text


def _clock(value, field="due_time"):
    if value in (None, ""):
        return None
    text = _clean_text(value, field, 8)
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?", text):
        raise PipedriveError(f"{field} must use HH:MM or HH:MM:SS")
    return text if len(text) == 8 else text + ":00"


def _duration(value):
    if value in (None, ""):
        return None
    text = _clean_text(value, "duration", 8)
    if not re.fullmatch(r"\d{2,3}:[0-5]\d(?::[0-5]\d)?", text):
        raise PipedriveError("duration must use HH:MM or HH:MM:SS")
    return text if len(text.split(":")) == 3 else text + ":00"


def _email(value):
    text = _clean_text(value, "email", 254).lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text):
        raise PipedriveError("email is not valid")
    return text


def _credentials():
    entry = _H["vault_get"]("pipedrive")
    token = None
    if isinstance(entry, str):
        token = entry.strip()
    elif isinstance(entry, dict):
        for key in (
            "PIPEDRIVE_TOKEN",
            "PIPEDRIVE_API_TOKEN",
            "api_token",
            "token",
            "x-api-token",
        ):
            if entry.get(key):
                token = str(entry[key]).strip()
                break
    if not token:
        raise PipedriveError(
            "Pipedrive credential missing. Open RailCall Studio > Connect > "
            "Pipedrive, paste PIPEDRIVE_TOKEN, and save it locally."
        )
    if len(token) < 16 or any(ch.isspace() for ch in token):
        raise PipedriveError(
            "Saved Pipedrive credential has an invalid shape; replace it in "
            "RailCall Studio > Connect > Pipedrive."
        )
    return token


def _safe_api_message(raw, status):
    if status in (401, 403):
        return "Pipedrive rejected the saved credential or its permissions"
    if status == 404:
        return "Pipedrive resource was not found or is not visible to this user"
    message = ""
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
        for key in ("error", "error_info", "message"):
            if isinstance(payload.get(key), str) and payload[key].strip():
                message = payload[key].strip()
                break
    except Exception:
        message = ""
    if not message:
        message = f"Pipedrive returned HTTP {status}"
    message = re.sub(r"(?i)(api[_-]?token|x-api-token)\s*[:=]\s*\S+", r"\1=[REDACTED]", message)
    message = re.sub(r"https?://\S+", "[URL REDACTED]", message)
    return message[:240]


def _sleep_seconds(headers, attempt):
    raw = ""
    try:
        raw = headers.get("Retry-After", "")
    except Exception:
        raw = ""
    try:
        delay = float(raw)
    except (TypeError, ValueError):
        delay = float(2 ** (attempt - 1))
    return max(0.0, min(delay, 10.0))


def _query_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    return value


def _request(method, version, path, params=None, body=None):
    token = _credentials()
    base = _V2 if version == 2 else _V1
    clean_params = {
        key: _query_value(value)
        for key, value in (params or {}).items()
        if value not in (None, "")
    }
    url = base + path
    if clean_params:
        url += "?" + urllib.parse.urlencode(clean_params)
    encoded = None
    headers = {
        "Accept": "application/json",
        "User-Agent": _USER_AGENT,
        "x-api-token": token,
    }
    if body is not None:
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"

    for attempt in range(1, _MAX_ATTEMPTS + 1):
        request = urllib.request.Request(url, data=encoded, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read(2_000_000)
                status = getattr(response, "status", None) or response.getcode()
        except urllib.error.HTTPError as error:
            raw = error.read(64_000)
            status = int(error.code)
            safe_to_retry = status == 429 or (method == "GET" and status in _RETRY_CODES)
            if safe_to_retry and attempt < _MAX_ATTEMPTS:
                time.sleep(_sleep_seconds(error.headers, attempt))
                continue
            if status == 429:
                raise PipedriveError(
                    f"Pipedrive rate limit persisted after {attempt} attempts; "
                    "no further request was sent"
                )
            raise PipedriveError(f"Pipedrive API HTTP {status}: {_safe_api_message(raw, status)}")
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            if method == "GET" and attempt < _MAX_ATTEMPTS:
                time.sleep(float(2 ** (attempt - 1)))
                continue
            if method == "GET":
                raise PipedriveError(
                    f"Pipedrive read failed after {attempt} attempts; no CRM write occurred"
                )
            raise PipedriveError(
                "Network failed after a Pipedrive write was sent; outcome is unknown. "
                "Verify the record in Pipedrive before approving a retry."
            ) from error

        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception as error:
            raise PipedriveError(
                f"Pipedrive returned non-JSON data (HTTP {status}); verify service status"
            ) from error
        if not isinstance(payload, dict):
            raise PipedriveError("Pipedrive returned an unexpected response shape")
        if payload.get("success") is False:
            safe = _safe_api_message(json.dumps(payload).encode("utf-8"), status)
            raise PipedriveError(f"Pipedrive refused the operation: {safe}")
        return payload, status, attempt

    raise PipedriveError("Pipedrive request stopped without a response")


def _data(payload):
    return payload.get("data")


def _items(payload):
    data = _data(payload)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and isinstance(data.get("items"), list):
        return data["items"]
    return []


def _next_cursor(payload):
    additional = payload.get("additional_data")
    if isinstance(additional, dict):
        return additional.get("next_cursor")
    return None


def _nested_id(value):
    if isinstance(value, dict):
        return value.get("id")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    return None


def _person_summary(source):
    item = source.get("item") if isinstance(source, dict) and isinstance(source.get("item"), dict) else source
    item = item if isinstance(item, dict) else {}
    organization = item.get("organization")
    return {
        "id": item.get("id"),
        "name": item.get("name"),
        "organization_id": _nested_id(organization) or _nested_id(item.get("org_id")),
        "owner_id": _nested_id(item.get("owner")) or _nested_id(item.get("owner_id")),
    }


def _deal_summary(source):
    item = source.get("item") if isinstance(source, dict) and isinstance(source.get("item"), dict) else source
    item = item if isinstance(item, dict) else {}
    return {
        "id": item.get("id"),
        "title": item.get("title"),
        "status": item.get("status"),
        "value": item.get("value"),
        "currency": item.get("currency"),
        "owner_id": _nested_id(item.get("owner")) or _nested_id(item.get("owner_id")),
        "person_id": _nested_id(item.get("person")) or _nested_id(item.get("person_id")),
        "organization_id": _nested_id(item.get("organization")) or _nested_id(item.get("org_id")),
        "pipeline_id": _nested_id(item.get("pipeline")) or _nested_id(item.get("pipeline_id")),
        "stage_id": _nested_id(item.get("stage")) or _nested_id(item.get("stage_id")),
        "update_time": item.get("update_time"),
        "expected_close_date": item.get("expected_close_date"),
    }


def _search_people_exact(email):
    payload, _, attempts = _request(
        "GET",
        2,
        "/persons/search",
        {"term": email, "fields": "email", "exact_match": True, "limit": 20},
    )
    matches = []
    for result in _items(payload):
        item = result.get("item") if isinstance(result, dict) else None
        if not isinstance(item, dict):
            continue
        emails = item.get("emails") or []
        normalized = {
            str(row.get("value") if isinstance(row, dict) else row).strip().lower()
            for row in emails
        }
        if email.lower() in normalized:
            matches.append(item)
    return matches, attempts


def _search_organizations_exact(name):
    payload, _, attempts = _request(
        "GET",
        2,
        "/organizations/search",
        {"term": name, "fields": "name", "exact_match": True, "limit": 20},
    )
    matches = []
    for result in _items(payload):
        item = result.get("item") if isinstance(result, dict) else None
        if isinstance(item, dict) and str(item.get("name") or "").strip().casefold() == name.casefold():
            matches.append(item)
    return matches, attempts


def _id_fields(inputs, mapping):
    output = {}
    for input_name, api_name in mapping.items():
        value = _positive_id(inputs.get(input_name), input_name)
        if value is not None:
            output[api_name] = value
    return output


def pipedrive_search_people(inputs, stamp):
    term = _clean_text(inputs.get("term"), "term", 200)
    field = str(inputs.get("field") or "").strip().lower()
    if field and field not in {"name", "email", "phone", "notes"}:
        raise PipedriveError("field must be one of: name, email, phone, notes")
    params = {
        "term": term,
        "fields": field or None,
        "organization_id": _positive_id(inputs.get("organization_id"), "organization_id"),
        "limit": _limit(inputs.get("limit")),
        "cursor": inputs.get("cursor"),
    }
    payload, _, attempts = _request("GET", 2, "/persons/search", params)
    people = [_person_summary(item) for item in _items(payload)]
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "search_people",
        "count": len(people),
        "people": people,
        "next_cursor": _next_cursor(payload),
        "attempts": attempts,
    }, None


def pipedrive_upsert_person(inputs, stamp):
    email = _email(inputs.get("email"))
    name = _clean_text(inputs.get("name"), "name", 255)
    phone = _optional_text(inputs.get("phone"), "phone", 80)
    org_id = _positive_id(inputs.get("organization_id"), "organization_id")
    owner_id = _positive_id(inputs.get("owner_id"), "owner_id")
    matches, search_attempts = _search_people_exact(email)
    body = {"name": name, "emails": [{"value": email, "primary": True, "label": "work"}]}
    if phone:
        body["phones"] = [{"value": phone, "primary": True, "label": "work"}]
    if org_id:
        body["org_id"] = org_id
    if owner_id:
        body["owner_id"] = owner_id

    if matches:
        existing = matches[0]
        changed = []
        if str(existing.get("name") or "").strip() != name:
            changed.append("name")
        existing_org = _nested_id(existing.get("organization")) or _nested_id(existing.get("org_id"))
        if org_id and existing_org != org_id:
            changed.append("organization_id")
        existing_owner = _nested_id(existing.get("owner")) or _nested_id(existing.get("owner_id"))
        if owner_id and existing_owner != owner_id:
            changed.append("owner_id")
        existing_phones = {
            str(row.get("value") if isinstance(row, dict) else row).strip()
            for row in (existing.get("phones") or [])
        }
        if phone and phone not in existing_phones:
            changed.append("phone")
        if not changed:
            return {
                "ok": True,
                "provider": "pipedrive",
                "operation": "upsert_person",
                "person_id": existing.get("id"),
                "action": "unchanged",
                "deduplicated": True,
                "changed_fields": [],
                "attempts": search_attempts,
            }, None
        payload, _, write_attempts = _request(
            "PATCH", 2, f"/persons/{_positive_id(existing.get('id'), 'person_id')}", body=body
        )
        person = _data(payload) or {}
        return {
            "ok": True,
            "provider": "pipedrive",
            "operation": "upsert_person",
            "person_id": person.get("id") or existing.get("id"),
            "action": "updated",
            "deduplicated": True,
            "changed_fields": changed,
            "attempts": search_attempts + write_attempts,
        }, None

    payload, _, write_attempts = _request("POST", 2, "/persons", body=body)
    person = _data(payload) or {}
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "upsert_person",
        "person_id": person.get("id"),
        "action": "created",
        "deduplicated": False,
        "changed_fields": sorted(body.keys()),
        "attempts": search_attempts + write_attempts,
    }, None


def pipedrive_upsert_organization(inputs, stamp):
    name = _clean_text(inputs.get("name"), "name", 255)
    address = _optional_text(inputs.get("address"), "address", 500)
    owner_id = _positive_id(inputs.get("owner_id"), "owner_id")
    matches, search_attempts = _search_organizations_exact(name)
    body = {"name": name}
    if address:
        body["address"] = address
    if owner_id:
        body["owner_id"] = owner_id

    if matches:
        existing = matches[0]
        changed = []
        if address and str(existing.get("address") or "").strip() != address:
            changed.append("address")
        existing_owner = _nested_id(existing.get("owner")) or _nested_id(existing.get("owner_id"))
        if owner_id and existing_owner != owner_id:
            changed.append("owner_id")
        if not changed:
            return {
                "ok": True,
                "provider": "pipedrive",
                "operation": "upsert_organization",
                "organization_id": existing.get("id"),
                "action": "unchanged",
                "deduplicated": True,
                "changed_fields": [],
                "attempts": search_attempts,
            }, None
        payload, _, write_attempts = _request(
            "PATCH",
            2,
            f"/organizations/{_positive_id(existing.get('id'), 'organization_id')}",
            body=body,
        )
        organization = _data(payload) or {}
        return {
            "ok": True,
            "provider": "pipedrive",
            "operation": "upsert_organization",
            "organization_id": organization.get("id") or existing.get("id"),
            "action": "updated",
            "deduplicated": True,
            "changed_fields": changed,
            "attempts": search_attempts + write_attempts,
        }, None

    payload, _, write_attempts = _request("POST", 2, "/organizations", body=body)
    organization = _data(payload) or {}
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "upsert_organization",
        "organization_id": organization.get("id"),
        "action": "created",
        "deduplicated": False,
        "changed_fields": sorted(body.keys()),
        "attempts": search_attempts + write_attempts,
    }, None



_BULK_MAX_ITEMS = 25


def _bulk_records(value):
    if not isinstance(value, list) or not value:
        raise PipedriveError(
            "items must be a non-empty array"
        )

    if len(value) > _BULK_MAX_ITEMS:
        raise PipedriveError(
            f"items may contain at most {_BULK_MAX_ITEMS} records"
        )

    records = []

    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise PipedriveError(
                f"items[{index}] must be an object"
            )

        records.append(dict(item))

    return records


def _bulk_upsert(
    inputs,
    stamp,
    operation,
    handler,
    id_field,
):
    records = _bulk_records(
        inputs.get("items")
    )

    results = []
    succeeded = 0
    failed = 0
    total_attempts = 0

    for index, record in enumerate(records):
        try:
            output, _ = handler(
                record,
                stamp,
            )
        except PipedriveError as error:
            failed += 1

            results.append(
                {
                    "index": index,
                    "ok": False,
                    "error": str(error),
                    "attempts": 0,
                }
            )

            continue

        succeeded += 1

        attempts = output.get("attempts", 0)

        if (
            isinstance(attempts, int)
            and not isinstance(attempts, bool)
        ):
            total_attempts += attempts
        else:
            attempts = 0

        results.append(
            {
                "index": index,
                "ok": True,
                id_field: output.get(id_field),
                "action": output.get("action"),
                "deduplicated": bool(
                    output.get("deduplicated")
                ),
                "changed_fields": (
                    output.get("changed_fields")
                    or []
                ),
                "attempts": attempts,
            }
        )

    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": operation,
        "requested": len(records),
        "succeeded": succeeded,
        "failed": failed,
        "partial_failure": failed > 0,
        "results": results,
        "attempts": total_attempts,
    }, None


def pipedrive_bulk_upsert_people(inputs, stamp):
    return _bulk_upsert(
        inputs,
        stamp,
        "bulk_upsert_people",
        pipedrive_upsert_person,
        "person_id",
    )


def pipedrive_bulk_upsert_organizations(inputs, stamp):
    return _bulk_upsert(
        inputs,
        stamp,
        "bulk_upsert_organizations",
        pipedrive_upsert_organization,
        "organization_id",
    )


def pipedrive_list_deals(inputs, stamp):
    status = str(inputs.get("status") or "open").strip().lower()
    if status not in {"open", "won", "lost", "deleted", "all_not_deleted"}:
        raise PipedriveError("status must be open, won, lost, deleted, or all_not_deleted")
    params = {
        "status": status,
        "owner_id": _positive_id(inputs.get("owner_id"), "owner_id"),
        "person_id": _positive_id(inputs.get("person_id"), "person_id"),
        "org_id": _positive_id(inputs.get("organization_id"), "organization_id"),
        "pipeline_id": _positive_id(inputs.get("pipeline_id"), "pipeline_id"),
        "stage_id": _positive_id(inputs.get("stage_id"), "stage_id"),
        "updated_since": (
            _rfc3339(inputs.get("updated_since"), "updated_since")
            if inputs.get("updated_since")
            else None
        ),
        "limit": _limit(inputs.get("limit")),
        "cursor": inputs.get("cursor"),
    }
    payload, _, attempts = _request("GET", 2, "/deals", params)
    deals = [_deal_summary(item) for item in _items(payload)]
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "list_deals",
        "count": len(deals),
        "deals": deals,
        "next_cursor": _next_cursor(payload),
        "attempts": attempts,
    }, None



def pipedrive_list_pipelines(inputs, stamp):
    params = {
        "limit": _limit(inputs.get("limit"), default=100, maximum=500),
        "cursor": inputs.get("cursor"),
    }
    payload, _, attempts = _request("GET", 2, "/pipelines", params)
    pipelines = [
        dict(item)
        for item in _items(payload)
        if isinstance(item, dict)
    ]
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "list_pipelines",
        "count": len(pipelines),
        "pipelines": pipelines,
        "next_cursor": _next_cursor(payload),
        "attempts": attempts,
    }, None


def pipedrive_list_stages(inputs, stamp):
    params = {
        "pipeline_id": _positive_id(
            inputs.get("pipeline_id"),
            "pipeline_id",
        ),
        "limit": _limit(inputs.get("limit"), default=100, maximum=500),
        "cursor": inputs.get("cursor"),
    }
    payload, _, attempts = _request("GET", 2, "/stages", params)
    stages = [
        dict(item)
        for item in _items(payload)
        if isinstance(item, dict)
    ]
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "list_stages",
        "count": len(stages),
        "stages": stages,
        "next_cursor": _next_cursor(payload),
        "attempts": attempts,
    }, None



def _list_field_metadata(inputs, path, operation):
    params = {
        "limit": _limit(inputs.get("limit"), default=100, maximum=500),
        "cursor": inputs.get("cursor"),
    }
    payload, _, attempts = _request("GET", 2, path, params)
    fields = [
        dict(item)
        for item in _items(payload)
        if isinstance(item, dict)
    ]
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": operation,
        "count": len(fields),
        "fields": fields,
        "next_cursor": _next_cursor(payload),
        "attempts": attempts,
    }, None


def pipedrive_list_deal_fields(inputs, stamp):
    return _list_field_metadata(
        inputs,
        "/dealFields",
        "list_deal_fields",
    )


def pipedrive_list_person_fields(inputs, stamp):
    return _list_field_metadata(
        inputs,
        "/personFields",
        "list_person_fields",
    )


def pipedrive_list_organization_fields(inputs, stamp):
    return _list_field_metadata(
        inputs,
        "/organizationFields",
        "list_organization_fields",
    )



def _nonnegative_int(value, field, default=0):
    if value in (None, ""):
        return default
    if isinstance(value, bool):
        raise PipedriveError(f"{field} must be a non-negative integer")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise PipedriveError(f"{field} must be a non-negative integer")
    if number < 0 or float(value) != number:
        raise PipedriveError(f"{field} must be a non-negative integer")
    return number


def _lead_uuid(value):
    text = _clean_text(value, "lead_id", 36)
    if not re.fullmatch(
        r"[0-9a-fA-F]{8}-"
        r"[0-9a-fA-F]{4}-"
        r"[0-9a-fA-F]{4}-"
        r"[0-9a-fA-F]{4}-"
        r"[0-9a-fA-F]{12}",
        text,
    ):
        raise PipedriveError("lead_id must be a valid UUID")
    return text.lower()


def _next_start(payload):
    additional = payload.get("additional_data")
    if not isinstance(additional, dict):
        return None
    pagination = additional.get("pagination")
    if not isinstance(pagination, dict):
        return None
    return pagination.get("next_start")


def pipedrive_list_leads(inputs, stamp):
    params = {
        "limit": _limit(inputs.get("limit"), default=100, maximum=500),
        "start": _nonnegative_int(inputs.get("start"), "start"),
        "owner_id": _positive_id(inputs.get("owner_id"), "owner_id"),
        "person_id": _positive_id(inputs.get("person_id"), "person_id"),
        "organization_id": _positive_id(
            inputs.get("organization_id"),
            "organization_id",
        ),
        "filter_id": _positive_id(inputs.get("filter_id"), "filter_id"),
        "updated_since": (
            _rfc3339(inputs.get("updated_since"), "updated_since")
            if inputs.get("updated_since")
            else None
        ),
        "sort": (
            _clean_text(inputs.get("sort"), "sort", 100)
            if inputs.get("sort")
            else None
        ),
    }

    payload, _, attempts = _request("GET", 1, "/leads", params)
    leads = [
        dict(item)
        for item in _items(payload)
        if isinstance(item, dict)
    ]

    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "list_leads",
        "count": len(leads),
        "leads": leads,
        "next_start": _next_start(payload),
        "attempts": attempts,
    }, None


def pipedrive_get_lead(inputs, stamp):
    lead_id = _lead_uuid(inputs.get("lead_id"))
    payload, _, attempts = _request("GET", 1, f"/leads/{lead_id}")
    lead = _data(payload)

    if not isinstance(lead, dict):
        raise PipedriveError("Pipedrive returned no lead data")

    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "get_lead",
        "lead": dict(lead),
        "attempts": attempts,
    }, None



_LEAD_CREATE_FIELDS = {
    "title",
    "owner_id",
    "label_ids",
    "person_id",
    "organization_id",
    "value",
    "expected_close_date",
    "visible_to",
    "was_seen",
    "origin_id",
    "channel",
    "channel_id",
    "custom_fields",
}

_LEAD_UPDATE_FIELDS = {
    "title",
    "owner_id",
    "label_ids",
    "person_id",
    "organization_id",
    "is_archived",
    "value",
    "expected_close_date",
    "visible_to",
    "was_seen",
    "channel",
    "channel_id",
    "custom_fields",
}


def _lead_value(value, allow_none=False):
    if value is None and allow_none:
        return None

    if not isinstance(value, dict):
        raise PipedriveError(
            "value must be an object containing amount and currency"
        )

    unknown = sorted(set(value) - {"amount", "currency"})
    if unknown:
        raise PipedriveError(
            "value contains unsupported fields: " + ", ".join(unknown)
        )

    if "amount" not in value or "currency" not in value:
        raise PipedriveError(
            "value must contain both amount and currency"
        )

    amount = value["amount"]

    if isinstance(amount, bool):
        raise PipedriveError(
            "value.amount must be zero or greater"
        )

    try:
        amount_number = float(amount)
    except (TypeError, ValueError):
        raise PipedriveError(
            "value.amount must be zero or greater"
        )

    if amount_number < 0:
        raise PipedriveError(
            "value.amount must be zero or greater"
        )

    amount_value = (
        int(amount_number)
        if amount_number.is_integer()
        else amount_number
    )

    currency = _clean_text(
        value["currency"],
        "value.currency",
        3,
    ).upper()

    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise PipedriveError(
            "value.currency must be a 3-letter ISO code"
        )

    return {
        "amount": amount_value,
        "currency": currency,
    }


def _lead_label_ids(value):
    if not isinstance(value, list):
        raise PipedriveError("label_ids must be an array")

    return [
        _positive_id(item, "label_ids")
        for item in value
    ]


def _lead_custom_fields(value):
    if not isinstance(value, dict):
        raise PipedriveError(
            "custom_fields must be an object"
        )

    output = {}

    for key, field_value in value.items():
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"[0-9a-fA-F]{40}", key)
        ):
            raise PipedriveError(
                "custom field keys must be 40-character API keys"
            )

        output[key] = field_value

    return output


def _lead_visible_to(value):
    text = _clean_text(value, "visible_to", 1)

    if text not in {"1", "3", "5", "7"}:
        raise PipedriveError(
            "visible_to must be one of 1, 3, 5, or 7"
        )

    return text


def _lead_boolean(value, field):
    if not isinstance(value, bool):
        raise PipedriveError(
            f"{field} must be a boolean"
        )

    return value


def _linked_record_id(value):
    if isinstance(value, dict):
        return value.get("id")

    return value


def _lead_write_body(raw, creating):
    if not isinstance(raw, dict) or not raw:
        field_name = "inputs" if creating else "changes"
        raise PipedriveError(
            f"{field_name} must be a non-empty object"
        )

    allowed = (
        _LEAD_CREATE_FIELDS
        if creating
        else _LEAD_UPDATE_FIELDS
    )

    unknown = sorted(set(raw) - allowed)

    if unknown:
        raise PipedriveError(
            "unsupported lead fields: " + ", ".join(unknown)
        )

    body = {}

    if creating:
        body["title"] = _clean_text(
            raw.get("title"),
            "title",
            255,
        )
    elif "title" in raw:
        body["title"] = _clean_text(
            raw["title"],
            "title",
            255,
        )

    for field in ("owner_id", "channel"):
        if field in raw:
            if raw[field] is None:
                raise PipedriveError(
                    f"{field} must be a positive integer"
                )

            body[field] = _positive_id(
                raw[field],
                field,
            )

    for field in ("person_id", "organization_id"):
        if field not in raw:
            continue

        if raw[field] is None:
            if creating:
                continue
            body[field] = None
        else:
            body[field] = _positive_id(
                raw[field],
                field,
            )

    if "label_ids" in raw:
        body["label_ids"] = _lead_label_ids(
            raw["label_ids"]
        )

    if "value" in raw:
        body["value"] = _lead_value(
            raw["value"],
            allow_none=not creating,
        )

    if "expected_close_date" in raw:
        if raw["expected_close_date"] is None:
            if creating:
                raise PipedriveError(
                    "expected_close_date must be a valid date"
                )
            body["expected_close_date"] = None
        else:
            body["expected_close_date"] = _date(
                raw["expected_close_date"],
                "expected_close_date",
            )

    if "visible_to" in raw:
        body["visible_to"] = _lead_visible_to(
            raw["visible_to"]
        )

    if "was_seen" in raw:
        body["was_seen"] = _lead_boolean(
            raw["was_seen"],
            "was_seen",
        )

    if "is_archived" in raw:
        body["is_archived"] = _lead_boolean(
            raw["is_archived"],
            "is_archived",
        )

    if "origin_id" in raw:
        body["origin_id"] = _clean_text(
            raw["origin_id"],
            "origin_id",
            255,
        )

    if "channel_id" in raw:
        if raw["channel_id"] is None:
            if not creating:
                body["channel_id"] = None
        else:
            body["channel_id"] = _clean_text(
                raw["channel_id"],
                "channel_id",
                255,
            )

    if "custom_fields" in raw:
        body.update(
            _lead_custom_fields(raw["custom_fields"])
        )

    if creating and not (
        body.get("person_id")
        or body.get("organization_id")
    ):
        raise PipedriveError(
            "create_lead requires person_id or organization_id"
        )

    if not body:
        raise PipedriveError(
            "lead changes contain no effective fields"
        )

    return body


def pipedrive_create_lead(inputs, stamp):
    body = _lead_write_body(
        inputs,
        creating=True,
    )

    payload, _, attempts = _request(
        "POST",
        1,
        "/leads",
        body=body,
    )

    lead = _data(payload)

    if not isinstance(lead, dict):
        raise PipedriveError(
            "Pipedrive returned no lead data after creation"
        )

    lead_id = lead.get("id")

    if not lead_id:
        raise PipedriveError(
            "Pipedrive returned no lead ID after creation"
        )

    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "create_lead",
        "lead_id": lead_id,
        "lead": dict(lead),
        "action": "created",
        "attempts": attempts,
    }, None


def pipedrive_update_lead(inputs, stamp):
    lead_id = _lead_uuid(
        inputs.get("lead_id")
    )

    desired = _lead_write_body(
        inputs.get("changes"),
        creating=False,
    )

    before_payload, _, read_attempts = _request(
        "GET",
        1,
        f"/leads/{lead_id}",
    )

    before = _data(before_payload)

    if not isinstance(before, dict):
        raise PipedriveError(
            "Pipedrive returned no lead data before update"
        )

    actual = {}

    for key, value in desired.items():
        current = before.get(key)

        if key in {"person_id", "organization_id"}:
            current = _linked_record_id(current)

        if current != value:
            actual[key] = value

    final_person_id = _linked_record_id(
        actual.get(
            "person_id",
            before.get("person_id"),
        )
    )

    final_organization_id = _linked_record_id(
        actual.get(
            "organization_id",
            before.get("organization_id"),
        )
    )

    if (
        final_person_id in (None, "")
        and final_organization_id in (None, "")
    ):
        raise PipedriveError(
            "a lead must remain linked to a person or organization"
        )

    if not actual:
        return {
            "ok": True,
            "provider": "pipedrive",
            "operation": "update_lead",
            "lead_id": lead_id,
            "action": "unchanged",
            "deduplicated": True,
            "changed_fields": [],
            "attempts": read_attempts,
        }, None

    payload, _, write_attempts = _request(
        "PATCH",
        1,
        f"/leads/{lead_id}",
        body=actual,
    )

    updated = _data(payload)

    if updated is None:
        updated = {}

    if not isinstance(updated, dict):
        raise PipedriveError(
            "Pipedrive returned invalid lead data after update"
        )

    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "update_lead",
        "lead_id": updated.get("id") or lead_id,
        "lead": dict(updated),
        "action": "updated",
        "deduplicated": False,
        "changed_fields": sorted(actual),
        "attempts": read_attempts + write_attempts,
    }, None


def pipedrive_get_deal(inputs, stamp):
    deal_id = _positive_id(inputs.get("deal_id"), "deal_id")
    payload, _, attempts = _request("GET", 2, f"/deals/{deal_id}")
    deal = _data(payload)
    if not isinstance(deal, dict):
        raise PipedriveError("Pipedrive returned no deal data")
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "get_deal",
        "deal": _deal_summary(deal),
        "attempts": attempts,
    }, None


def _deal_duplicate(title, person_id, org_id):
    params = {
        "term": title,
        "fields": "title",
        "exact_match": True,
        "status": "open",
        "person_id": person_id,
        "organization_id": org_id,
        "limit": 20,
    }
    payload, _, attempts = _request("GET", 2, "/deals/search", params)
    for result in _items(payload):
        summary = _deal_summary(result)
        if str(summary.get("title") or "").strip().casefold() != title.casefold():
            continue
        if person_id and summary.get("person_id") != person_id:
            continue
        if org_id and summary.get("organization_id") != org_id:
            continue
        return summary, attempts
    return None, attempts


def pipedrive_create_deal(inputs, stamp):
    title = _clean_text(inputs.get("title"), "title", 255)
    person_id = _positive_id(inputs.get("person_id"), "person_id")
    org_id = _positive_id(inputs.get("organization_id"), "organization_id")
    if not person_id and not org_id:
        raise PipedriveError(
            "create_deal requires person_id or organization_id so duplicate prevention is reliable"
        )
    duplicate, search_attempts = _deal_duplicate(title, person_id, org_id)
    if duplicate:
        return {
            "ok": True,
            "provider": "pipedrive",
            "operation": "create_deal",
            "deal_id": duplicate.get("id"),
            "action": "existing_open_deal_reused",
            "deduplicated": True,
            "attempts": search_attempts,
        }, None

    body = {"title": title}
    body.update(
        _id_fields(
            inputs,
            {
                "person_id": "person_id",
                "organization_id": "org_id",
                "owner_id": "owner_id",
                "pipeline_id": "pipeline_id",
                "stage_id": "stage_id",
            },
        )
    )
    if inputs.get("value") is not None:
        value = float(inputs["value"])
        if value < 0:
            raise PipedriveError("value must be zero or greater")
        body["value"] = value
    if inputs.get("currency"):
        currency = _clean_text(inputs.get("currency"), "currency", 3).upper()
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise PipedriveError("currency must be a 3-letter ISO code")
        body["currency"] = currency
    if inputs.get("expected_close_date"):
        body["expected_close_date"] = _date(inputs["expected_close_date"], "expected_close_date")
    payload, _, write_attempts = _request("POST", 2, "/deals", body=body)
    deal = _data(payload) or {}
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "create_deal",
        "deal_id": deal.get("id"),
        "action": "created",
        "deduplicated": False,
        "attempts": search_attempts + write_attempts,
    }, None


_DEAL_CHANGE_FIELDS = {
    "title",
    "owner_id",
    "person_id",
    "organization_id",
    "pipeline_id",
    "stage_id",
    "value",
    "currency",
    "status",
    "probability",
    "lost_reason",
    "expected_close_date",
    "visible_to",
    "label_ids",
    "custom_fields",
}


def _deal_changes(raw):
    if not isinstance(raw, dict) or not raw:
        raise PipedriveError("changes must be a non-empty object")
    unknown = sorted(set(raw) - _DEAL_CHANGE_FIELDS)
    if unknown:
        raise PipedriveError("changes contains forbidden fields: " + ", ".join(unknown))
    body = dict(raw)
    if "organization_id" in body:
        body["org_id"] = body.pop("organization_id")
    for field in ("owner_id", "person_id", "org_id", "pipeline_id", "stage_id", "visible_to"):
        if field in body:
            body[field] = _positive_id(body[field], field)
    if "title" in body:
        body["title"] = _clean_text(body["title"], "title", 255)
    if "currency" in body:
        body["currency"] = _clean_text(body["currency"], "currency", 3).upper()
        if not re.fullmatch(r"[A-Z]{3}", body["currency"]):
            raise PipedriveError("currency must be a 3-letter ISO code")
    if "status" in body:
        body["status"] = _clean_text(body["status"], "status", 8).lower()
        if body["status"] not in {"open", "won", "lost"}:
            raise PipedriveError("status must be open, won, or lost")
    if "value" in body:
        body["value"] = float(body["value"])
        if body["value"] < 0:
            raise PipedriveError("value must be zero or greater")
    if "probability" in body:
        if isinstance(body["probability"], bool):
            raise PipedriveError(
                "probability must be a whole-number percentage between 0 and 100"
            )
        try:
            probability = float(body["probability"])
        except (TypeError, ValueError):
            raise PipedriveError(
                "probability must be a whole-number percentage between 0 and 100"
            )
        if not probability.is_integer() or not 0 <= probability <= 100:
            raise PipedriveError(
                "probability must be a whole-number percentage between 0 and 100"
            )
        # Pipedrive's live v2 validator rejects JSON floats such as 72.0 even
        # when mathematically integral. Preserve the API's integer wire shape.
        body["probability"] = int(probability)
    if "expected_close_date" in body:
        body["expected_close_date"] = _date(body["expected_close_date"], "expected_close_date")
    if "lost_reason" in body:
        body["lost_reason"] = _clean_text(body["lost_reason"], "lost_reason", 255)
    if "label_ids" in body:
        if not isinstance(body["label_ids"], list):
            raise PipedriveError("label_ids must be an array")
        body["label_ids"] = [_positive_id(value, "label_ids") for value in body["label_ids"]]
    if "custom_fields" in body and not isinstance(body["custom_fields"], dict):
        raise PipedriveError("custom_fields must be an object")
    return body


def pipedrive_update_deal(inputs, stamp):
    deal_id = _positive_id(inputs.get("deal_id"), "deal_id")
    desired = _deal_changes(inputs.get("changes"))
    before_payload, _, read_attempts = _request("GET", 2, f"/deals/{deal_id}")
    before = _data(before_payload)
    if not isinstance(before, dict):
        raise PipedriveError("Pipedrive returned no deal data before update")
    actual = {}
    for key, value in desired.items():
        current = before.get(key)
        if key == "org_id" and current is None:
            current = before.get("organization_id")
        if current != value:
            actual[key] = value
    if not actual:
        return {
            "ok": True,
            "provider": "pipedrive",
            "operation": "update_deal",
            "deal_id": deal_id,
            "action": "unchanged",
            "deduplicated": True,
            "changed_fields": [],
            "attempts": read_attempts,
        }, None
    payload, _, write_attempts = _request("PATCH", 2, f"/deals/{deal_id}", body=actual)
    deal = _data(payload) or {}
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "update_deal",
        "deal_id": deal.get("id") or deal_id,
        "action": "updated",
        "deduplicated": False,
        "changed_fields": sorted(
            "organization_id" if key == "org_id" else key for key in actual
        ),
        "attempts": read_attempts + write_attempts,
    }, None


def pipedrive_add_note(inputs, stamp):
    content = _clean_text(inputs.get("content"), "content", 100_000)
    if re.search(r"(?i)<\s*script\b", content):
        raise PipedriveError("content must not contain script tags")
    targets = _id_fields(
        inputs,
        {
            "deal_id": "deal_id",
            "person_id": "person_id",
            "organization_id": "org_id",
        },
    )
    if len(targets) != 1:
        raise PipedriveError(
            "add_note requires exactly one of deal_id, person_id, or organization_id"
        )
    body = {"content": content, **targets}
    payload, _, attempts = _request("POST", 1, "/notes", body=body)
    note = _data(payload) or {}
    target_name = next(iter(targets))
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "add_note",
        "note_id": note.get("id"),
        "attached_to": f"{target_name}:{targets[target_name]}",
        "attempts": attempts,
    }, None


def _activity_duplicate(subject, activity_type, due_date, due_time, links):
    params = {"done": False, "limit": 100, **links}
    payload, _, attempts = _request("GET", 2, "/activities", params)
    for activity in _items(payload):
        if not isinstance(activity, dict):
            continue
        if str(activity.get("subject") or "").strip().casefold() != subject.casefold():
            continue
        if str(activity.get("type") or "call") != activity_type:
            continue
        if str(activity.get("due_date") or "") != due_date:
            continue
        existing_time = _clock(activity.get("due_time")) if activity.get("due_time") else None
        if existing_time != due_time:
            continue
        matched = True
        for key, value in links.items():
            if value and _nested_id(activity.get(key)) != value:
                matched = False
                break
        if matched:
            return activity, attempts
    return None, attempts


def pipedrive_schedule_activity(inputs, stamp):
    subject = _clean_text(inputs.get("subject"), "subject", 255)
    activity_type = str(inputs.get("type") or "call").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", activity_type):
        raise PipedriveError("type contains unsupported characters")
    due_date = _date(inputs.get("due_date"), "due_date")
    due_time = _clock(inputs.get("due_time"))
    duration = _duration(inputs.get("duration"))
    links = _id_fields(
        inputs,
        {
            "deal_id": "deal_id",
            "person_id": "person_id",
            "organization_id": "org_id",
        },
    )
    if not links:
        raise PipedriveError(
            "schedule_activity requires deal_id, person_id, or organization_id"
        )
    duplicate, search_attempts = _activity_duplicate(
        subject, activity_type, due_date, due_time, links
    )
    if duplicate:
        return {
            "ok": True,
            "provider": "pipedrive",
            "operation": "schedule_activity",
            "activity_id": duplicate.get("id"),
            "action": "existing_open_activity_reused",
            "deduplicated": True,
            "attempts": search_attempts,
        }, None
    body = {
        "subject": subject,
        "type": activity_type,
        "due_date": due_date,
        **links,
    }
    if due_time:
        body["due_time"] = due_time
    if duration:
        body["duration"] = duration
    owner_id = _positive_id(inputs.get("owner_id"), "owner_id")
    if owner_id:
        body["owner_id"] = owner_id
    note = _optional_text(inputs.get("note"), "note", 10_000)
    if note:
        body["note"] = note
    payload, _, write_attempts = _request("POST", 2, "/activities", body=body)
    activity = _data(payload) or {}
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "schedule_activity",
        "activity_id": activity.get("id"),
        "action": "created",
        "deduplicated": False,
        "attempts": search_attempts + write_attempts,
    }, None


def pipedrive_complete_activity(inputs, stamp):
    activity_id = _positive_id(inputs.get("activity_id"), "activity_id")
    payload, _, read_attempts = _request("GET", 2, f"/activities/{activity_id}")
    activity = _data(payload)
    if not isinstance(activity, dict):
        raise PipedriveError("Pipedrive returned no activity data")
    if bool(activity.get("done")):
        return {
            "ok": True,
            "provider": "pipedrive",
            "operation": "complete_activity",
            "activity_id": activity_id,
            "action": "already_complete",
            "deduplicated": True,
            "attempts": read_attempts,
        }, None
    payload, _, write_attempts = _request(
        "PATCH", 2, f"/activities/{activity_id}", body={"done": True}
    )
    completed = _data(payload) or {}
    return {
        "ok": True,
        "provider": "pipedrive",
        "operation": "complete_activity",
        "activity_id": completed.get("id") or activity_id,
        "action": "completed",
        "deduplicated": False,
        "attempts": read_attempts + write_attempts,
    }, None
