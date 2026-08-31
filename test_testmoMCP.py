import unittest

from testmoMCP import _build_update_test_case_payload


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
        payload = _build_update_test_case_payload(case_id=7009056)

        self.assertEqual(payload, {"ids": [7009056]})


if __name__ == "__main__":
    unittest.main()
