"""Lambda handler to run deterministic Rule Engine & Lifecycle Merge."""

from typing import Any

from lifecycle_advisor.domain.decision_policy import evaluate_evidence_bundle


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for EvaluateRules state."""
    bundle = event.get("evidence_bundle", event)
    evaluation = evaluate_evidence_bundle(bundle)
    return {
        "scan_id": evaluation["scan_id"],
        "bucket": evaluation["bucket"],
        "decision": evaluation["decision"],
        "evidence_bundle": bundle,
        "recommendations": evaluation["recommendations"],
        "lifecycle_merge": evaluation["lifecycle_merge"],
    }
