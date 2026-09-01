import unittest
from unittest.mock import patch

import testmoMCP
from testmoMCP import (
    _build_create_test_case_payload,
    _build_test_result_payload,
    _build_update_test_case_payload,
    _find_run_test_id,
    _format_steps_from_json_list,
    _match_status_id,
    parse_steps_to_testmo_format,
)


class CreateTestCasePayloadTests(unittest.TestCase):
    def test_includes_expiration_date_when_provided(self):
        payload = _build_create_test_case_payload(
            title="Orders header Projects tab shows Beta badge",
            description="Preconditions",
            folder_id=392018,
            template_id=2,
            custom_expiration_date="2030-12-31",
            steps="1. Open Orders | Expected: Projects tab is visible"
        )

        self.assertEqual(payload["custom_expiration_date"], "2030-12-31")
        self.assertEqual(payload["folder_id"], 392018)
        self.assertEqual(
            payload["custom_steps"][0]["text1"],
            "<p>Open Orders</p>"
        )

    def test_uses_env_default_expiration_date(self):
        original = testmoMCP.TESTMO_DEFAULT_EXPIRATION_DATE
        testmoMCP.TESTMO_DEFAULT_EXPIRATION_DATE = "2030-12-31"
        try:
            payload = _build_create_test_case_payload(title="Empty project state")
            self.assertEqual(payload["custom_expiration_date"], "2030-12-31")
        finally:
            testmoMCP.TESTMO_DEFAULT_EXPIRATION_DATE = original


class UpdateTestCasePayloadTests(unittest.TestCase):
    def test_includes_expiration_date_with_folder_move(self):
        payload = _build_update_test_case_payload(
            case_id=7009056,
            folder_id=392018,
            custom_expiration_date="2030-12-31"
        )

        self.assertEqual(
            payload,
            {
                "ids": [7009056],
                "folder_id": 392018,
                "custom_expiration_date": "2030-12-31"
            }
        )

    def test_omits_unspecified_optional_fields(self):
        original = testmoMCP.TESTMO_DEFAULT_EXPIRATION_DATE
        testmoMCP.TESTMO_DEFAULT_EXPIRATION_DATE = None
        try:
            payload = _build_update_test_case_payload(case_id=7009056)
            self.assertEqual(payload, {"ids": [7009056]})
        finally:
            testmoMCP.TESTMO_DEFAULT_EXPIRATION_DATE = original

    def test_includes_description_and_parsed_steps(self):
        payload = _build_update_test_case_payload(
            case_id=7009056,
            description="<p>Updated preconditions</p>",
            steps="1. Open Financials | Expected: Revenue excludes quotes",
            custom_expiration_date="2030-12-31"
        )

        self.assertEqual(payload["custom_description"], "<p>Updated preconditions</p>")
        self.assertEqual(
            payload["custom_steps"],
            [{
                "text1": "<p>Open Financials</p>",
                "text3": "<p>Revenue excludes quotes</p>"
            }]
        )


class StepFormattingTests(unittest.TestCase):
    def test_parse_numbered_steps_with_expected(self):
        steps = parse_steps_to_testmo_format(
            "1. Click New project | Expected: Modal opens\n2. Save | Expected: Project is created"
        )
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[1]["text3"], "<p>Project is created</p>")

    def test_json_steps_accept_simple_and_testmo_formats(self):
        formatted = _format_steps_from_json_list([
            {"content": "Open Quotes", "expected": "Filters are available"},
            {"text1": "<p>Apply Project #</p>", "text3": "<p>Matching quotes remain</p>"}
        ])
        self.assertEqual(formatted[0]["text1"], "<p>Open Quotes</p>")
        self.assertEqual(formatted[1]["text3"], "<p>Matching quotes remain</p>")


class StatusMatchingTests(unittest.TestCase):
    def test_matches_passed_failed_aliases(self):
        statuses = [
            {"id": 2, "name": "Passed", "system_name": "passed"},
            {"id": 3, "name": "Failed", "system_name": "failed"},
            {"id": 4, "name": "Blocked", "system_name": "blocked"}
        ]
        self.assertEqual(_match_status_id(statuses, "pass"), 2)
        self.assertEqual(_match_status_id(statuses, "FAILED"), 3)
        self.assertEqual(_match_status_id(statuses, "4"), 4)


class RunResultTests(unittest.IsolatedAsyncioTestCase):
    async def test_lists_run_tests_via_latest_results_endpoint(self):
        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "result": [{
                        "id": 538,
                        "run_id": 87,
                        "test_id": 4201,
                        "case_id": 35802,
                        "status_id": 2
                    }]
                }

        class Client:
            def __init__(self):
                self.requested_url = None

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc_value, traceback):
                return False

            async def get(self, url, headers):
                self.requested_url = url
                return Response()

        original_url = testmoMCP.TESTMO_BASE_URL
        original_token = testmoMCP.TESTMO_TOKEN
        testmoMCP.TESTMO_BASE_URL = "https://example.testmo.net"
        testmoMCP.TESTMO_TOKEN = "test-token"
        try:
            client = Client()
            with patch("testmoMCP.httpx.AsyncClient", return_value=client):
                output = await testmoMCP.list_run_tests(run_id=87)

            self.assertEqual(
                client.requested_url,
                "https://example.testmo.net/api/v1/runs/87/results"
                "?get_latest_result=true&per_page=100"
            )
            self.assertIn("Test ID: 4201 | Case ID: 35802 | Status ID: 2", output)
        finally:
            testmoMCP.TESTMO_BASE_URL = original_url
            testmoMCP.TESTMO_TOKEN = original_token

    async def test_finds_run_test_id_via_results_endpoint(self):
        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {
                    "result": [{
                        "id": 538,
                        "run_id": 87,
                        "test_id": 4201,
                        "case_id": 35802,
                        "status_id": 2
                    }]
                }

        class Client:
            def __init__(self):
                self.requested_url = None

            async def get(self, url, headers):
                self.requested_url = url
                return Response()

        original_url = testmoMCP.TESTMO_BASE_URL
        original_token = testmoMCP.TESTMO_TOKEN
        testmoMCP.TESTMO_BASE_URL = "https://example.testmo.net"
        testmoMCP.TESTMO_TOKEN = "test-token"
        try:
            client = Client()
            test_id = await _find_run_test_id(client, run_id=87, case_id=35802)

            self.assertEqual(test_id, 4201)
            self.assertEqual(
                client.requested_url,
                "https://example.testmo.net/api/v1/runs/87/results"
                "?case_id=35802&get_latest_result=true&per_page=100"
            )
        finally:
            testmoMCP.TESTMO_BASE_URL = original_url
            testmoMCP.TESTMO_TOKEN = original_token

    def test_builds_documented_result_payload(self):
        payload = _build_test_result_payload(
            status_id=3,
            comment="<p>Login button unresponsive.</p>",
            elapsed=45
        )

        self.assertEqual(
            payload,
            {
                "status_id": 3,
                "comment": "<p>Login button unresponsive.</p>",
                "elapsed": 45
            }
        )
        self.assertNotIn("note", payload)


if __name__ == "__main__":
    unittest.main()
