import io
import json
import types
import unittest
import urllib.error
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
HANDLER_PATH = ROOT / "handlers" / "handler.py"
MANIFEST_PATH = ROOT / "module.json"
TEST_TOKEN = "test-token-000000000000000000000000"


def load_handler(vault_entry=None):
    helpers = {
        "vault_get": lambda provider: (
            vault_entry
            if vault_entry is not None
            else {"PIPEDRIVE_TOKEN": TEST_TOKEN}
        )
    }
    namespace = {
        "__name__": "railcall_module_pipedrive_test",
        "__file__": str(HANDLER_PATH),
        "__rc_helpers__": helpers,
    }
    source = HANDLER_PATH.read_bytes()
    exec(compile(source, str(HANDLER_PATH), "exec"), namespace)
    return types.SimpleNamespace(**namespace)


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, maximum=-1):
        raw = json.dumps(self.payload).encode("utf-8")
        return raw if maximum < 0 else raw[:maximum]

    def getcode(self):
        return self.status


def http_error(code, payload, headers=None):
    return urllib.error.HTTPError(
        "https://api.pipedrive.com/redacted",
        code,
        "error",
        headers or {},
        io.BytesIO(json.dumps(payload).encode("utf-8")),
    )


class ModuleShapeTests(unittest.TestCase):
    def test_manifest_has_twenty_one_real_commands(self):
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        commands = manifest["commands"]
        self.assertEqual(21, len(commands))
        self.assertEqual(21, len({command["id"] for command in commands}))
        self.assertEqual(
            {"read", "write_requires_approval"},
            {command["mode"] for command in commands},
        )
        self.assertTrue(all(command["receipt_required"] for command in commands))
        self.assertTrue(all(command["provider"] == "pipedrive" for command in commands))

    def test_every_command_has_matching_handler(self):
        module = load_handler()
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        for command in manifest["commands"]:
            function_name = command["id"].replace(".", "_").replace("-", "_")
            self.assertTrue(callable(getattr(module, function_name, None)), function_name)


class RequestTrustTests(unittest.TestCase):
    def setUp(self):
        self.module = load_handler()

    def test_token_is_header_only(self):
        seen = {}

        def fake_open(request, timeout):
            seen["url"] = request.full_url
            seen["headers"] = dict(request.header_items())
            return FakeResponse({"success": True, "data": []})

        with mock.patch.object(self.module.urllib.request, "urlopen", fake_open):
            self.module._request("GET", 2, "/deals", {"limit": 1})
        self.assertNotIn(TEST_TOKEN, seen["url"])
        self.assertEqual(TEST_TOKEN, seen["headers"]["X-api-token"])

    def test_missing_token_fails_without_network(self):
        module = load_handler(vault_entry={})
        with mock.patch.object(module.urllib.request, "urlopen") as opened:
            with self.assertRaisesRegex(module.PipedriveError, "credential missing"):
                module._request("GET", 2, "/deals")
        opened.assert_not_called()

    def test_read_retries_429_then_succeeds(self):
        responses = [
            http_error(429, {"success": False, "error": "rate limit"}, {"Retry-After": "0"}),
            FakeResponse({"success": True, "data": []}),
        ]

        def fake_open(request, timeout):
            result = responses.pop(0)
            if isinstance(result, Exception):
                raise result
            return result

        with mock.patch.object(self.module.urllib.request, "urlopen", fake_open), mock.patch.object(
            self.module.time, "sleep"
        ):
            _, _, attempts = self.module._request("GET", 2, "/deals")
        self.assertEqual(2, attempts)

    def test_write_network_failure_is_not_retried(self):
        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            side_effect=urllib.error.URLError("offline"),
        ) as opened:
            with self.assertRaisesRegex(self.module.PipedriveError, "outcome is unknown"):
                self.module._request("POST", 2, "/deals", body={"title": "X"})
        self.assertEqual(1, opened.call_count)




class PipelineStageDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.module = load_handler()

    def test_list_pipelines_returns_items_and_cursor(self):
        seen = {}

        def fake_open(request, timeout):
            seen["method"] = request.get_method()
            seen["url"] = request.full_url
            return FakeResponse(
                {
                    "success": True,
                    "data": [
                        {
                            "id": 1,
                            "name": "Sales Pipeline",
                            "active": True,
                        }
                    ],
                    "additional_data": {
                        "next_cursor": "pipeline-next"
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = self.module.pipedrive_list_pipelines(
                {
                    "limit": 50,
                    "cursor": "pipeline-start",
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual("GET", seen["method"])
        self.assertIn("pipelines", seen["url"])
        self.assertEqual("list_pipelines", output["operation"])
        self.assertEqual(1, output["count"])
        self.assertEqual("Sales Pipeline", output["pipelines"][0]["name"])
        self.assertEqual("pipeline-next", output["next_cursor"])
        self.assertEqual(1, output["attempts"])

    def test_list_stages_filters_by_pipeline(self):
        seen = {}

        def fake_open(request, timeout):
            seen["method"] = request.get_method()
            seen["url"] = request.full_url
            return FakeResponse(
                {
                    "success": True,
                    "data": [
                        {
                            "id": 7,
                            "name": "Qualified",
                            "pipeline_id": 3,
                        }
                    ],
                    "additional_data": {
                        "next_cursor": None
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = self.module.pipedrive_list_stages(
                {
                    "pipeline_id": 3,
                    "limit": 25,
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual("GET", seen["method"])
        self.assertIn("stages", seen["url"])
        self.assertIn("pipeline_id=3", seen["url"])
        self.assertEqual("list_stages", output["operation"])
        self.assertEqual(1, output["count"])
        self.assertEqual("Qualified", output["stages"][0]["name"])
        self.assertEqual(3, output["stages"][0]["pipeline_id"])
        self.assertIsNone(output["next_cursor"])
        self.assertEqual(1, output["attempts"])




class FieldDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.module = load_handler()

    def _assert_field_command(
        self,
        function_name,
        endpoint,
        operation,
    ):
        seen = {}

        def fake_open(request, timeout):
            seen["method"] = request.get_method()
            seen["url"] = request.full_url
            return FakeResponse(
                {
                    "success": True,
                    "data": [
                        {
                            "field_code": "custom_region",
                            "field_name": "Region",
                            "field_type": "varchar",
                        }
                    ],
                    "additional_data": {
                        "next_cursor": "field-next"
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = getattr(
                self.module,
                function_name,
            )(
                {
                    "limit": 25,
                    "cursor": "field-start",
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual("GET", seen["method"])
        self.assertIn(endpoint, seen["url"])
        self.assertIn("limit=25", seen["url"])
        self.assertIn("cursor=field-start", seen["url"])
        self.assertEqual(operation, output["operation"])
        self.assertEqual(1, output["count"])
        self.assertEqual(
            "custom_region",
            output["fields"][0]["field_code"],
        )
        self.assertEqual(
            "varchar",
            output["fields"][0]["field_type"],
        )
        self.assertEqual(
            "field-next",
            output["next_cursor"],
        )
        self.assertEqual(1, output["attempts"])

    def test_list_deal_fields_returns_metadata(self):
        self._assert_field_command(
            "pipedrive_list_deal_fields",
            "dealFields",
            "list_deal_fields",
        )

    def test_list_person_fields_returns_metadata(self):
        self._assert_field_command(
            "pipedrive_list_person_fields",
            "personFields",
            "list_person_fields",
        )

    def test_list_organization_fields_returns_metadata(self):
        self._assert_field_command(
            "pipedrive_list_organization_fields",
            "organizationFields",
            "list_organization_fields",
        )




class LeadsInboxReadTests(unittest.TestCase):
    def setUp(self):
        self.module = load_handler()

    def test_list_leads_returns_items_filters_and_next_start(self):
        seen = {}

        def fake_open(request, timeout):
            seen["method"] = request.get_method()
            seen["url"] = request.full_url

            return FakeResponse(
                {
                    "success": True,
                    "data": [
                        {
                            "id": "a0b1c2d3-e4f5-4678-9abc-def012345678",
                            "title": "Northstar Logistics",
                            "person_id": 5,
                            "organization_id": 6,
                        }
                    ],
                    "additional_data": {
                        "pagination": {
                            "next_start": 70
                        }
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = self.module.pipedrive_list_leads(
                {
                    "limit": 50,
                    "start": 20,
                    "owner_id": 4,
                    "person_id": 5,
                    "organization_id": 6,
                    "filter_id": 7,
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual("GET", seen["method"])
        self.assertIn("/leads", seen["url"])
        self.assertIn("limit=50", seen["url"])
        self.assertIn("start=20", seen["url"])
        self.assertIn("owner_id=4", seen["url"])
        self.assertIn("person_id=5", seen["url"])
        self.assertIn("organization_id=6", seen["url"])
        self.assertIn("filter_id=7", seen["url"])

        self.assertEqual("list_leads", output["operation"])
        self.assertEqual(1, output["count"])
        self.assertEqual(
            "Northstar Logistics",
            output["leads"][0]["title"],
        )
        self.assertEqual(70, output["next_start"])
        self.assertEqual(1, output["attempts"])

    def test_get_lead_validates_and_returns_uuid_lead(self):
        seen = {}
        supplied_id = "A0B1C2D3-E4F5-4678-9ABC-DEF012345678"
        normalized_id = supplied_id.lower()

        def fake_open(request, timeout):
            seen["method"] = request.get_method()
            seen["url"] = request.full_url

            return FakeResponse(
                {
                    "success": True,
                    "data": {
                        "id": normalized_id,
                        "title": "Enterprise Expansion",
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = self.module.pipedrive_get_lead(
                {
                    "lead_id": supplied_id,
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual("GET", seen["method"])
        self.assertIn(
            f"/leads/{normalized_id}",
            seen["url"],
        )
        self.assertEqual("get_lead", output["operation"])
        self.assertEqual(
            normalized_id,
            output["lead"]["id"],
        )
        self.assertEqual(
            "Enterprise Expansion",
            output["lead"]["title"],
        )
        self.assertEqual(1, output["attempts"])

    def test_get_lead_rejects_invalid_uuid_before_network(self):
        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
        ) as opened:
            with self.assertRaisesRegex(
                self.module.PipedriveError,
                "valid UUID",
            ):
                self.module.pipedrive_get_lead(
                    {
                        "lead_id": "not-a-valid-lead-id",
                    },
                    "stamp",
                )

        opened.assert_not_called()




class LeadsInboxWriteTests(unittest.TestCase):
    LEAD_ID = "a0b1c2d3-e4f5-4678-9abc-def012345678"
    CUSTOM_KEY = "a" * 40

    def setUp(self):
        self.module = load_handler()

    def test_create_lead_requires_person_or_organization(self):
        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
        ) as opened:
            with self.assertRaisesRegex(
                self.module.PipedriveError,
                "requires person_id or organization_id",
            ):
                self.module.pipedrive_create_lead(
                    {
                        "title": "Unlinked opportunity",
                    },
                    "stamp",
                )

        opened.assert_not_called()

    def test_create_lead_sends_normalized_payload(self):
        seen = {}

        def fake_open(request, timeout):
            seen["method"] = request.get_method()
            seen["url"] = request.full_url
            seen["body"] = json.loads(
                request.data.decode("utf-8")
            )

            return FakeResponse(
                {
                    "success": True,
                    "data": {
                        "id": self.LEAD_ID,
                        "title": "Northstar Expansion",
                        "person_id": 5,
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = self.module.pipedrive_create_lead(
                {
                    "title": "Northstar Expansion",
                    "person_id": 5,
                    "value": {
                        "amount": "1200.00",
                        "currency": "usd",
                    },
                    "visible_to": "3",
                    "was_seen": False,
                    "custom_fields": {
                        self.CUSTOM_KEY: "West",
                    },
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual("POST", seen["method"])
        self.assertIn("/leads", seen["url"])
        self.assertEqual(
            "Northstar Expansion",
            seen["body"]["title"],
        )
        self.assertEqual(5, seen["body"]["person_id"])
        self.assertEqual(
            {
                "amount": 1200,
                "currency": "USD",
            },
            seen["body"]["value"],
        )
        self.assertEqual(
            "West",
            seen["body"][self.CUSTOM_KEY],
        )
        self.assertNotIn(
            "custom_fields",
            seen["body"],
        )
        self.assertEqual(
            self.LEAD_ID,
            output["lead_id"],
        )
        self.assertEqual("created", output["action"])
        self.assertEqual(1, output["attempts"])

    def test_update_lead_nested_link_id_noop_does_not_patch(self):
        methods = []

        def fake_open(request, timeout):
            method = request.get_method()
            methods.append(method)

            if method != "GET":
                raise AssertionError(
                    "No PATCH should be sent for an unchanged lead"
                )

            return FakeResponse(
                {
                    "success": True,
                    "data": {
                        "id": self.LEAD_ID,
                        "title": "Existing Lead",
                        "person_id": {
                            "id": 5,
                        },
                        "organization_id": None,
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = self.module.pipedrive_update_lead(
                {
                    "lead_id": self.LEAD_ID,
                    "changes": {
                        "title": "Existing Lead",
                        "person_id": 5,
                    },
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual(["GET"], methods)
        self.assertEqual("unchanged", output["action"])
        self.assertTrue(output["deduplicated"])
        self.assertEqual([], output["changed_fields"])
        self.assertEqual(1, output["attempts"])

    def test_update_lead_sends_only_changed_fields(self):
        seen = {
            "methods": [],
        }

        def fake_open(request, timeout):
            method = request.get_method()
            seen["methods"].append(method)

            if method == "GET":
                return FakeResponse(
                    {
                        "success": True,
                        "data": {
                            "id": self.LEAD_ID,
                            "title": "Old Lead Title",
                            "person_id": {
                                "id": 5,
                            },
                            "organization_id": None,
                        },
                    }
                )

            seen["patch_body"] = json.loads(
                request.data.decode("utf-8")
            )

            return FakeResponse(
                {
                    "success": True,
                    "data": {
                        "id": self.LEAD_ID,
                        "title": "New Lead Title",
                        "person_id": {
                            "id": 5,
                        },
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            output, receipt = self.module.pipedrive_update_lead(
                {
                    "lead_id": self.LEAD_ID,
                    "changes": {
                        "title": "New Lead Title",
                        "person_id": 5,
                    },
                },
                "stamp",
            )

        self.assertIsNone(receipt)
        self.assertEqual(
            ["GET", "PATCH"],
            seen["methods"],
        )
        self.assertEqual(
            {
                "title": "New Lead Title",
            },
            seen["patch_body"],
        )
        self.assertEqual("updated", output["action"])
        self.assertFalse(output["deduplicated"])
        self.assertEqual(
            ["title"],
            output["changed_fields"],
        )
        self.assertEqual(2, output["attempts"])

    def test_update_lead_refuses_to_remove_every_link(self):
        methods = []

        def fake_open(request, timeout):
            method = request.get_method()
            methods.append(method)

            if method != "GET":
                raise AssertionError(
                    "No PATCH should be sent when validation fails"
                )

            return FakeResponse(
                {
                    "success": True,
                    "data": {
                        "id": self.LEAD_ID,
                        "title": "Linked Lead",
                        "person_id": {
                            "id": 5,
                        },
                        "organization_id": None,
                    },
                }
            )

        with mock.patch.object(
            self.module.urllib.request,
            "urlopen",
            fake_open,
        ):
            with self.assertRaisesRegex(
                self.module.PipedriveError,
                "must remain linked",
            ):
                self.module.pipedrive_update_lead(
                    {
                        "lead_id": self.LEAD_ID,
                        "changes": {
                            "person_id": None,
                        },
                    },
                    "stamp",
                )

        self.assertEqual(["GET"], methods)




class BulkUpsertTests(unittest.TestCase):
    def setUp(self):
        self.module = load_handler()

    def test_bulk_rejects_empty_items(self):
        with self.assertRaisesRegex(
            self.module.PipedriveError,
            "non-empty array",
        ):
            self.module.pipedrive_bulk_upsert_people(
                {
                    "items": [],
                },
                "stamp",
            )

    def test_bulk_rejects_more_than_twenty_five_items(self):
        with self.assertRaisesRegex(
            self.module.PipedriveError,
            "at most 25 records",
        ):
            self.module.pipedrive_bulk_upsert_people(
                {
                    "items": [
                        {
                            "name": f"Person {index}",
                            "email": f"person{index}@example.com",
                        }
                        for index in range(26)
                    ],
                },
                "stamp",
            )

    def test_bulk_people_continues_after_one_record_fails(self):
        calls = []

        def fake_upsert_person(record, stamp):
            calls.append(record["email"])

            if record["email"] == "bad@example.com":
                raise self.module.PipedriveError(
                    "invalid person record"
                )

            person_id = (
                101
                if record["email"] == "first@example.com"
                else 103
            )

            attempts = (
                2
                if person_id == 101
                else 3
            )

            return {
                "ok": True,
                "provider": "pipedrive",
                "operation": "upsert_person",
                "person_id": person_id,
                "action": "created",
                "deduplicated": False,
                "changed_fields": [
                    "name",
                    "emails",
                ],
                "attempts": attempts,
            }, None

        function_globals = (
            self.module
            .pipedrive_bulk_upsert_people
            .__globals__
        )

        with mock.patch.dict(
            function_globals,
            {
                "pipedrive_upsert_person":
                    fake_upsert_person,
            },
        ):
            output, receipt = (
                self.module.pipedrive_bulk_upsert_people(
                    {
                        "items": [
                            {
                                "name": "First Person",
                                "email": "first@example.com",
                            },
                            {
                                "name": "Broken Person",
                                "email": "bad@example.com",
                            },
                            {
                                "name": "Third Person",
                                "email": "third@example.com",
                            },
                        ],
                    },
                    "stamp",
                )
            )

        self.assertIsNone(receipt)
        self.assertEqual(
            [
                "first@example.com",
                "bad@example.com",
                "third@example.com",
            ],
            calls,
        )
        self.assertEqual(
            "bulk_upsert_people",
            output["operation"],
        )
        self.assertEqual(3, output["requested"])
        self.assertEqual(2, output["succeeded"])
        self.assertEqual(1, output["failed"])
        self.assertTrue(output["partial_failure"])
        self.assertEqual(5, output["attempts"])

        self.assertTrue(output["results"][0]["ok"])
        self.assertEqual(
            101,
            output["results"][0]["person_id"],
        )

        self.assertFalse(output["results"][1]["ok"])
        self.assertEqual(
            1,
            output["results"][1]["index"],
        )
        self.assertIn(
            "invalid person record",
            output["results"][1]["error"],
        )

        self.assertTrue(output["results"][2]["ok"])
        self.assertEqual(
            103,
            output["results"][2]["person_id"],
        )

    def test_bulk_organizations_returns_independent_results(self):
        counter = {
            "value": 200,
        }

        def fake_upsert_organization(record, stamp):
            counter["value"] += 1

            return {
                "ok": True,
                "provider": "pipedrive",
                "operation": "upsert_organization",
                "organization_id": counter["value"],
                "action": "created",
                "deduplicated": False,
                "changed_fields": [
                    "name",
                ],
                "attempts": 1,
            }, None

        function_globals = (
            self.module
            .pipedrive_bulk_upsert_organizations
            .__globals__
        )

        with mock.patch.dict(
            function_globals,
            {
                "pipedrive_upsert_organization":
                    fake_upsert_organization,
            },
        ):
            output, receipt = (
                self.module
                .pipedrive_bulk_upsert_organizations(
                    {
                        "items": [
                            {
                                "name": "Northstar Logistics",
                            },
                            {
                                "name": "Summit Systems",
                            },
                        ],
                    },
                    "stamp",
                )
            )

        self.assertIsNone(receipt)
        self.assertEqual(
            "bulk_upsert_organizations",
            output["operation"],
        )
        self.assertEqual(2, output["requested"])
        self.assertEqual(2, output["succeeded"])
        self.assertEqual(0, output["failed"])
        self.assertFalse(output["partial_failure"])
        self.assertEqual(2, output["attempts"])
        self.assertEqual(
            201,
            output["results"][0]["organization_id"],
        )
        self.assertEqual(
            202,
            output["results"][1]["organization_id"],
        )


class BusinessSafetyTests(unittest.TestCase):
    def setUp(self):
        self.module = load_handler()

    def test_person_upsert_noop_does_not_patch(self):
        payload = {
            "success": True,
            "data": {
                "items": [
                    {
                        "item": {
                            "id": 41,
                            "name": "Casey Doe",
                            "emails": ["casey@example.test"],
                            "phones": [],
                        }
                    }
                ]
            },
        }
        with mock.patch.object(
            self.module.urllib.request, "urlopen", return_value=FakeResponse(payload)
        ) as opened:
            output, artifact = self.module.pipedrive_upsert_person(
                {"email": "casey@example.test", "name": "Casey Doe"}, "stamp"
            )
        self.assertIsNone(artifact)
        self.assertEqual("unchanged", output["action"])
        self.assertTrue(output["deduplicated"])
        self.assertEqual(1, opened.call_count)
        self.assertEqual("GET", opened.call_args.args[0].method)

    def test_create_deal_reuses_exact_open_match(self):
        payload = {
            "success": True,
            "data": {
                "items": [
                    {
                        "item": {
                            "id": 88,
                            "title": "Renewal ACME",
                            "status": "open",
                            "organization": {"id": 7},
                        }
                    }
                ]
            },
        }
        with mock.patch.object(
            self.module.urllib.request, "urlopen", return_value=FakeResponse(payload)
        ) as opened:
            output, _ = self.module.pipedrive_create_deal(
                {"title": "Renewal ACME", "organization_id": 7}, "stamp"
            )
        self.assertEqual(88, output["deal_id"])
        self.assertTrue(output["deduplicated"])
        self.assertEqual(1, opened.call_count)

    def test_complete_activity_is_idempotent(self):
        payload = {"success": True, "data": {"id": 91, "done": True}}
        with mock.patch.object(
            self.module.urllib.request, "urlopen", return_value=FakeResponse(payload)
        ) as opened:
            output, _ = self.module.pipedrive_complete_activity(
                {"activity_id": 91}, "stamp"
            )
        self.assertEqual("already_complete", output["action"])
        self.assertTrue(output["deduplicated"])
        self.assertEqual(1, opened.call_count)

    def test_deal_update_refuses_unknown_fields_before_network(self):
        with mock.patch.object(self.module.urllib.request, "urlopen") as opened:
            with self.assertRaisesRegex(self.module.PipedriveError, "forbidden fields"):
                self.module.pipedrive_update_deal(
                    {"deal_id": 5, "changes": {"api_token": "never"}}, "stamp"
                )
        opened.assert_not_called()

    def test_deal_update_sends_probability_as_json_integer(self):
        sent = {}

        def fake_open(request, timeout):
            if request.method == "GET":
                return FakeResponse(
                    {
                        "success": True,
                        "data": {
                            "id": 5,
                            "probability": 10,
                            "organization_id": None,
                        },
                    }
                )
            sent["body"] = json.loads(request.data.decode("utf-8"))
            return FakeResponse({"success": True, "data": {"id": 5}})

        with mock.patch.object(self.module.urllib.request, "urlopen", fake_open):
            output, _ = self.module.pipedrive_update_deal(
                {
                    "deal_id": 5,
                    "changes": {"organization_id": 3, "probability": 72},
                },
                "stamp",
            )

        self.assertEqual(72, sent["body"]["probability"])
        self.assertIs(type(sent["body"]["probability"]), int)
        self.assertEqual(3, sent["body"]["org_id"])
        self.assertEqual(
            ["organization_id", "probability"], output["changed_fields"]
        )

    def test_note_requires_exactly_one_target(self):
        with self.assertRaisesRegex(self.module.PipedriveError, "exactly one"):
            self.module.pipedrive_add_note(
                {"content": "Follow-up", "deal_id": 1, "person_id": 2}, "stamp"
            )

    def test_deal_requires_identity_for_deduplication(self):
        with self.assertRaisesRegex(self.module.PipedriveError, "person_id or organization_id"):
            self.module.pipedrive_create_deal({"title": "Ambiguous"}, "stamp")


if __name__ == "__main__":
    unittest.main()
