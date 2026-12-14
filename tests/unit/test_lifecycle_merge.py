import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lifecycle_advisor.domain.lifecycle_merge import merge_lifecycle_rules


class TestLifecycleMerge(unittest.TestCase):
    def test_merge_appends_rule_and_preserves_existing(self):
        existing = [
            {
                "ID": "abort-multipart",
                "Status": "Enabled",
                "Filter": {},
                "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
            }
        ]
        candidate = [
            {
                "ID": "reports-to-standard-ia",
                "Status": "Enabled",
                "Filter": {"And": {"Prefix": "reports/", "ObjectSizeGreaterThan": 131072}},
                "Transitions": [{"Days": 30, "StorageClass": "STANDARD_IA"}],
            }
        ]
        result = merge_lifecycle_rules(existing, candidate)
        self.assertEqual(result["conflicts"], [])
        self.assertEqual(len(result["proposed_config"]["Rules"]), 2)
        self.assertIn("reports-to-standard-ia", result["diff"])

    def test_duplicate_rule_id_detected_as_conflict(self):
        existing = [{"ID": "abort-multipart", "Status": "Enabled", "Filter": {}}]
        candidate = [{"ID": "abort-multipart", "Status": "Enabled", "Filter": {}}]
        result = merge_lifecycle_rules(existing, candidate)
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(result["conflicts"][0]["type"], "DUPLICATE_RULE_ID")
        self.assertEqual(len(result["proposed_config"]["Rules"]), 1)

    def test_conflicting_transition_days_detected(self):
        existing = [
            {
                "ID": "reports-glacier-10d",
                "Status": "Enabled",
                "Filter": {"Prefix": "reports/"},
                "Transitions": [{"Days": 10, "StorageClass": "GLACIER"}],
            }
        ]
        candidate = [
            {
                "ID": "reports-ia-30d",
                "Status": "Enabled",
                "Filter": {"Prefix": "reports/"},
                "Transitions": [{"Days": 30, "StorageClass": "STANDARD_IA"}],
            }
        ]
        result = merge_lifecycle_rules(existing, candidate)
        self.assertTrue(any(c["type"] == "TRANSITION_CONFLICT" for c in result["conflicts"]))


if __name__ == "__main__":
    unittest.main()
