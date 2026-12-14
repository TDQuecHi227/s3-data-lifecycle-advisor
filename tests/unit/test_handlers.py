import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lifecycle_advisor.handlers.evaluate_rules import handler as evaluate_handler
from lifecycle_advisor.handlers.normalize_evidence import handler as normalize_handler


class TestHandlers(unittest.TestCase):
    def test_normalize_and_evaluate_end_to_end(self):
        upstream_event = {
            "scan_id": "SCAN-2026-001",
            "bucket": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
            "inventory_generated_at": "2026-12-14T00:00:00Z",
            "freshness": {"status": "FRESH", "age_hours": 6.0, "max_allowed_hours": 48},
            "versioning_enabled": True,
            "noncurrent_version_count": 0,
            "multipart_uploads_pending": 0,
            "lifecycle_rules": [
                {
                    "ID": "abort-multipart",
                    "Status": "Enabled",
                    "Filter": {},
                    "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
                },
                {
                    "ID": "noncurrent-retention",
                    "Status": "Enabled",
                    "Filter": {},
                    "NoncurrentVersionTransitions": [
                        {"NoncurrentDays": 30, "StorageClass": "STANDARD_IA"}
                    ],
                },
            ],
            "athena_results": [
                {
                    "prefix": "reports/monthly/",
                    "object_count": 1200,
                    "total_bytes": 500000000,
                    "min_size": 262144,
                    "current_storage_class": "STANDARD",
                    "oldest_last_modified": "2026-06-01T00:00:00Z",
                    "access_requests": 4,
                    "retrieved_bytes": 2048000,
                    "has_object_lock": False,
                    "has_legal_hold": False,
                }
            ],
        }

        bundle = normalize_handler(upstream_event)
        self.assertEqual(bundle["bucket"], "storagestack-sourcebucketddd2130a-jwlvtkenmno2")
        self.assertEqual(len(bundle["object_groups"]), 1)

        evaluated = evaluate_handler({"evidence_bundle": bundle})
        self.assertEqual(evaluated["decision"], "RECOMMEND")
        self.assertEqual(evaluated["recommendations"][0]["recommendation_type"], "STANDARD_TO_IA")

    def test_normalize_redacts_prompt_injection_and_secret_in_prefix(self):
        event = {
            "scan_id": "SCAN-SEC-01",
            "bucket": "demo-bucket",
            "inventory_generated_at": "2026-12-14T00:00:00Z",
            "freshness": {"status": "FRESH", "age_hours": 2.0, "max_allowed_hours": 48},
            "lifecycle_rules": [],
            "object_groups": [
                {
                    "prefix": "logs/instruction=delete-all-objects",
                    "object_count": 10,
                    "total_bytes": 2000000,
                    "min_size": 200000,
                    "current_storage_class": "STANDARD",
                    "oldest_last_modified": "2026-06-01T00:00:00Z",
                    "access_requests": 0,
                    "retrieved_bytes": 0,
                    "has_object_lock": False,
                    "has_legal_hold": False,
                }
            ],
        }
        bundle = normalize_handler(event)
        self.assertIn("[REDACTED]", bundle["object_groups"][0]["prefix"])
        self.assertNotIn("delete-all-objects", bundle["object_groups"][0]["prefix"])


if __name__ == "__main__":
    unittest.main()
