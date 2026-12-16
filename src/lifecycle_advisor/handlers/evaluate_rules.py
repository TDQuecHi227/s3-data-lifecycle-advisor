"""Lambda handler to run deterministic Rule Engine & Lifecycle Merge."""

from typing import Any

from lifecycle_advisor.domain.decision_policy import evaluate_evidence_bundle
from lifecycle_advisor.observability import emit_metric, track_failures


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for EvaluateRules state."""
    bundle = event.get("evidence_bundle", event)
    evaluation = evaluate_evidence_bundle(bundle)
    recs = evaluation["recommendations"]
    emit_metric("RecommendationsGenerated", len(recs), scan_id=evaluation["scan_id"])
    if evaluation["decision"] == "ESCALATE":
        emit_metric("RecommendationsEscalated", max(1, sum(1 for r in recs if r.get("requires_approval"))), scan_id=evaluation["scan_id"])
    conflicts = (evaluation.get("lifecycle_merge") or {}).get("conflicts") or []
    if conflicts:
        emit_metric("LifecycleConflictsDetected", len(conflicts), scan_id=evaluation["scan_id"])
    return {
        "scan_id": evaluation["scan_id"],
        "bucket": evaluation["bucket"],
        "decision": evaluation["decision"],
        "evidence_bundle": bundle,
        "recommendations": evaluation["recommendations"],
        "lifecycle_merge": evaluation["lifecycle_merge"],
    }
