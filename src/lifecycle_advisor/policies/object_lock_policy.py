"""Object Lock and Legal Hold safety policy."""

from lifecycle_advisor.domain.enums import RecommendationType, RiskLevel
from lifecycle_advisor.domain.models import ObjectGroup, Recommendation


def evaluate_object_lock(group: ObjectGroup) -> Recommendation | None:
    """Escalate any group protected by Object Lock or Legal Hold for human review."""
    if not (group.has_object_lock or group.has_legal_hold):
        return None

    reasons = []
    refs = []
    if group.has_object_lock:
        reasons.append("Object Lock retention is enabled")
        refs.append("inventory:object_lock_mode")
    if group.has_legal_hold:
        reasons.append("Legal Hold is ON")
        refs.append("inventory:object_lock_legal_hold_status")

    return Recommendation(
        recommendation_type=RecommendationType.NEEDS_EVIDENCE,
        bucket=group.bucket,
        prefix=group.prefix,
        reason=f"{' and '.join(reasons)}; owner must validate retention and compliance rules before any lifecycle change.",
        risk=RiskLevel.HIGH,
        requires_approval=True,
        evidence_refs=tuple(refs),
    )
