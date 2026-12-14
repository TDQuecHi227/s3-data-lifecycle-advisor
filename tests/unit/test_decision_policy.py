import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from lifecycle_advisor.domain.decision_policy import evaluate_evidence_bundle
from lifecycle_advisor.domain.enums import AdvisorDecision, RecommendationType, RiskLevel
from lifecycle_advisor.domain.models import ObjectGroup
from lifecycle_advisor.policies.object_lock_policy import evaluate_object_lock
from lifecycle_advisor.policies.retention_policy import evaluate_bucket_governance
from lifecycle_advisor.policies.storage_class_policy import evaluate_storage_class_group

NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)


def _group(**overrides) -> ObjectGroup:
    base = {
        "bucket": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
        "prefix": "reports/monthly/",
        "object_count": 1200,
        "total_bytes": 500_000_000,
        "min_size": 262_144,  # 256 KiB >= 128 KiB
        "current_storage_class": "STANDARD",
        "oldest_last_modified": NOW - timedelta(days=90),
        "access_requests": 5,
        "retrieved_bytes": 1_000_000,
        "has_object_lock": False,
        "has_legal_hold": False,
        "expected_retention_days": None,
    }
    base.update(overrides)
    return ObjectGroup(**base)


class TestDecisionPolicy(unittest.TestCase):
    def test_valid_standard_ia_candidate(self):
        rec = evaluate_storage_class_group(_group(), now=NOW)
        self.assertIsNotNone(rec)
        self.assertEqual(rec.recommendation_type, RecommendationType.STANDARD_TO_IA)
        self.assertEqual(rec.proposed_storage_class, "STANDARD_IA")
        self.assertTrue(rec.requires_approval)

    def test_small_object_below_128kb_not_recommended_for_ia(self):
        rec = evaluate_storage_class_group(_group(min_size=4096), now=NOW)
        self.assertIsNotNone(rec)
        self.assertEqual(rec.recommendation_type, RecommendationType.NEEDS_EVIDENCE)
        self.assertIsNone(rec.proposed_storage_class)

    def test_object_younger_than_30_days_no_action(self):
        rec = evaluate_storage_class_group(
            _group(oldest_last_modified=NOW - timedelta(days=15)), now=NOW
        )
        self.assertIsNotNone(rec)
        self.assertEqual(rec.recommendation_type, RecommendationType.NO_ACTION)
        self.assertFalse(rec.requires_approval)

    def test_missing_access_evidence_returns_needs_evidence(self):
        rec = evaluate_storage_class_group(_group(access_requests=None), now=NOW)
        self.assertIsNotNone(rec)
        self.assertEqual(rec.recommendation_type, RecommendationType.NEEDS_EVIDENCE)

    def test_high_access_keeps_standard(self):
        rec = evaluate_storage_class_group(_group(access_requests=500), now=NOW)
        self.assertIsNotNone(rec)
        self.assertEqual(rec.recommendation_type, RecommendationType.NO_ACTION)

    def test_object_lock_or_legal_hold_escalates_high_risk(self):
        rec = evaluate_object_lock(_group(has_object_lock=True, has_legal_hold=True))
        self.assertIsNotNone(rec)
        self.assertEqual(rec.risk, RiskLevel.HIGH)
        self.assertTrue(rec.requires_approval)
        self.assertEqual(rec.recommendation_type, RecommendationType.NEEDS_EVIDENCE)

    def test_governance_checks_missing_lifecycle_abort_and_noncurrent(self):
        findings = evaluate_bucket_governance(
            bucket="demo-bucket",
            lifecycle_rules=[],
            versioning_enabled=True,
            noncurrent_version_count=120,
            multipart_uploads_pending=5,
        )
        types = {f.recommendation_type for f in findings}
        self.assertIn(RecommendationType.MISSING_LIFECYCLE, types)
        self.assertIn(RecommendationType.ABORT_MULTIPART, types)
        self.assertIn(RecommendationType.NONCURRENT_VERSION_POLICY, types)

    def test_stale_inventory_escalates_and_skips_transitions(self):
        bundle = {
            "scan_id": "SCAN-STALE-01",
            "bucket": "demo-bucket",
            "inventory_generated_at": "2026-12-01T00:00:00Z",
            "freshness": {"status": "STALE", "age_hours": 72.0, "max_allowed_hours": 48},
            "versioning_enabled": True,
            "multipart_uploads_pending": 0,
            "lifecycle_rules": [],
            "object_groups": [],
        }
        result = evaluate_evidence_bundle(bundle, now=NOW)
        self.assertEqual(result["decision"], str(AdvisorDecision.ESCALATE))
        self.assertEqual(
            result["recommendations"][0]["recommendation_type"],
            str(RecommendationType.NEEDS_EVIDENCE),
        )


if __name__ == "__main__":
    unittest.main()
