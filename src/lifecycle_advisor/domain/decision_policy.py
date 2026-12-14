"""Main deterministic Rule Engine orchestrating all safety and lifecycle policies."""

from datetime import datetime
from typing import Any

from lifecycle_advisor.domain.enums import (
    AdvisorDecision,
    FreshnessStatus,
    RecommendationType,
    RiskLevel,
)
from lifecycle_advisor.domain.lifecycle_merge import merge_lifecycle_rules
from lifecycle_advisor.domain.models import ObjectGroup, Recommendation
from lifecycle_advisor.policies.object_lock_policy import evaluate_object_lock
from lifecycle_advisor.policies.retention_policy import evaluate_bucket_governance
from lifecycle_advisor.policies.storage_class_policy import evaluate_storage_class_group


def _parse_group(raw: dict[str, Any]) -> ObjectGroup:
    raw_dt = raw["oldest_last_modified"]
    parsed_dt = datetime.fromisoformat(raw_dt.replace("Z", "+00:00"))
    return ObjectGroup(
        bucket=raw["bucket"],
        prefix=raw["prefix"],
        object_count=raw["object_count"],
        total_bytes=raw["total_bytes"],
        min_size=raw["min_size"],
        current_storage_class=raw["current_storage_class"],
        oldest_last_modified=parsed_dt,
        access_requests=raw.get("access_requests"),
        retrieved_bytes=raw.get("retrieved_bytes"),
        has_object_lock=bool(raw.get("has_object_lock", False)),
        has_legal_hold=bool(raw.get("has_legal_hold", False)),
        expected_retention_days=raw.get("expected_retention_days"),
    )


def evaluate_evidence_bundle(
    bundle: dict[str, Any],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Run deterministic policy checks and lifecycle merge on a normalized evidence bundle."""
    bucket = bundle["bucket"]
    freshness_status = bundle.get("freshness", {}).get("status", FreshnessStatus.STALE)
    existing_rules = bundle.get("lifecycle_rules", [])

    if freshness_status == FreshnessStatus.STALE:
        stale_rec = Recommendation(
            recommendation_type=RecommendationType.NEEDS_EVIDENCE,
            bucket=bucket,
            prefix="",
            reason="Inventory data is STALE (> max allowed hours); skipping lifecycle transitions.",
            risk=RiskLevel.HIGH,
            requires_approval=True,
            evidence_refs=("inventory:freshness",),
        )
        return {
            "scan_id": bundle["scan_id"],
            "bucket": bucket,
            "decision": str(AdvisorDecision.ESCALATE),
            "recommendations": [stale_rec.to_dict()],
            "lifecycle_merge": merge_lifecycle_rules(existing_rules, []),
        }

    recommendations: list[Recommendation] = []
    recommendations.extend(
        evaluate_bucket_governance(
            bucket=bucket,
            lifecycle_rules=existing_rules,
            versioning_enabled=bool(bundle.get("versioning_enabled", False)),
            noncurrent_version_count=int(bundle.get("noncurrent_version_count", 0)),
            multipart_uploads_pending=int(bundle.get("multipart_uploads_pending", 0)),
        )
    )

    for raw_group in bundle.get("object_groups", []):
        group = _parse_group(raw_group)
        lock_finding = evaluate_object_lock(group)
        if lock_finding is not None:
            recommendations.append(lock_finding)
            continue

        sc_finding = evaluate_storage_class_group(group, now=now)
        if sc_finding is not None:
            recommendations.append(sc_finding)

    candidate_rules = [
        r.proposed_rule
        for r in recommendations
        if r.proposed_rule is not None
    ]
    merge_result = merge_lifecycle_rules(existing_rules, candidate_rules)

    for conflict in merge_result["conflicts"]:
        recommendations.append(
            Recommendation(
                recommendation_type=RecommendationType.LIFECYCLE_CONFLICT,
                bucket=bucket,
                prefix="",
                reason=conflict["detail"],
                risk=RiskLevel.HIGH,
                requires_approval=True,
                evidence_refs=("s3:get_bucket_lifecycle_configuration",),
            )
        )

    has_escalation = any(
        r.risk == RiskLevel.HIGH or r.recommendation_type == RecommendationType.LIFECYCLE_CONFLICT
        for r in recommendations
    )
    has_actionable = any(
        r.recommendation_type
        not in {RecommendationType.NO_ACTION, RecommendationType.NEEDS_EVIDENCE}
        for r in recommendations
    )

    if has_escalation:
        decision = AdvisorDecision.ESCALATE
    elif has_actionable:
        decision = AdvisorDecision.RECOMMEND
    else:
        decision = AdvisorDecision.REJECT

    return {
        "scan_id": bundle["scan_id"],
        "bucket": bucket,
        "decision": str(decision),
        "recommendations": [r.to_dict() for r in recommendations],
        "lifecycle_merge": merge_result,
    }
