"""Storage class transition policy (128 KiB boundary, age vs access evidence, min duration)."""

from datetime import datetime, timezone

from lifecycle_advisor.domain.enums import RecommendationType, RiskLevel
from lifecycle_advisor.domain.models import ObjectGroup, Recommendation

MIN_TRANSITION_SIZE_BYTES = 131_072  # 128 KiB
STANDARD_IA_MIN_DAYS = 30
GLACIER_MIN_DAYS = 90
DEEP_ARCHIVE_MIN_DAYS = 180
LOW_ACCESS_REQUEST_THRESHOLD = 100


def age_days(last_modified: datetime, now: datetime | None = None) -> int:
    """Calculate object age in whole days from last_modified."""
    now = now or datetime.now(timezone.utc)
    if last_modified.tzinfo is None:
        last_modified = last_modified.replace(tzinfo=timezone.utc)
    return max(0, (now - last_modified).days)


def _rule_slug(prefix: str, suffix: str) -> str:
    clean = prefix.strip("/").replace("/", "-") or "root"
    return f"{clean}-{suffix}"


def evaluate_storage_class_group(
    group: ObjectGroup, now: datetime | None = None
) -> Recommendation | None:
    """Evaluate a single ObjectGroup for safe storage class transition."""
    if group.current_storage_class != "STANDARD":
        return None

    if group.min_size < MIN_TRANSITION_SIZE_BYTES:
        return Recommendation(
            recommendation_type=RecommendationType.NEEDS_EVIDENCE,
            bucket=group.bucket,
            prefix=group.prefix,
            reason=(
                "Group contains objects below the 128 KiB (131,072 bytes) transition boundary; "
                "transition fees and minimum size charges may outweigh savings."
            ),
            risk=RiskLevel.MEDIUM,
            requires_approval=True,
            evidence_refs=("inventory:size",),
        )

    object_age = age_days(group.oldest_last_modified, now=now)
    if object_age < STANDARD_IA_MIN_DAYS:
        return Recommendation(
            recommendation_type=RecommendationType.NO_ACTION,
            bucket=group.bucket,
            prefix=group.prefix,
            reason=f"Oldest object is {object_age} days old (< {STANDARD_IA_MIN_DAYS} days minimum for Standard-IA).",
            risk=RiskLevel.LOW,
            requires_approval=False,
            evidence_refs=("inventory:last_modified",),
        )

    # Critical safety rule: LastModifiedDate alone never proves low access frequency.
    if group.access_requests is None:
        return Recommendation(
            recommendation_type=RecommendationType.NEEDS_EVIDENCE,
            bucket=group.bucket,
            prefix=group.prefix,
            reason=(
                "Age evidence meets threshold, but access-pattern evidence is missing; "
                "cannot infer low access from LastModifiedDate alone."
            ),
            risk=RiskLevel.MEDIUM,
            requires_approval=True,
            evidence_refs=("inventory:last_modified",),
        )

    if group.access_requests > LOW_ACCESS_REQUEST_THRESHOLD:
        return Recommendation(
            recommendation_type=RecommendationType.NO_ACTION,
            bucket=group.bucket,
            prefix=group.prefix,
            reason=f"High access activity ({group.access_requests} requests); keep in STANDARD.",
            risk=RiskLevel.LOW,
            requires_approval=False,
            evidence_refs=("storage-class-analysis:requests",),
        )

    retention = group.expected_retention_days
    if (
        object_age >= DEEP_ARCHIVE_MIN_DAYS
        and group.access_requests == 0
        and retention is not None
        and retention >= DEEP_ARCHIVE_MIN_DAYS
    ):
        return Recommendation(
            recommendation_type=RecommendationType.STANDARD_TO_DEEP_ARCHIVE,
            bucket=group.bucket,
            prefix=group.prefix,
            reason=(
                f"Objects are >= {DEEP_ARCHIVE_MIN_DAYS} days old with zero recorded access and "
                f"long retention ({retention} days); candidate for GLACIER DEEP ARCHIVE."
            ),
            risk=RiskLevel.HIGH,
            requires_approval=True,
            evidence_refs=("inventory:last_modified", "inventory:size", "storage-class-analysis:requests"),
            proposed_storage_class="DEEP_ARCHIVE",
            proposed_rule=_build_transition_rule(group.prefix, DEEP_ARCHIVE_MIN_DAYS, "DEEP_ARCHIVE"),
        )

    if (
        object_age >= GLACIER_MIN_DAYS
        and group.access_requests == 0
        and retention is not None
        and retention >= GLACIER_MIN_DAYS
    ):
        return Recommendation(
            recommendation_type=RecommendationType.STANDARD_TO_GLACIER,
            bucket=group.bucket,
            prefix=group.prefix,
            reason=(
                f"Objects are >= {GLACIER_MIN_DAYS} days old with zero recorded access and "
                f"retention >= {GLACIER_MIN_DAYS} days; candidate for GLACIER Flexible Retrieval."
            ),
            risk=RiskLevel.MEDIUM,
            requires_approval=True,
            evidence_refs=("inventory:last_modified", "inventory:size", "storage-class-analysis:requests"),
            proposed_storage_class="GLACIER",
            proposed_rule=_build_transition_rule(group.prefix, GLACIER_MIN_DAYS, "GLACIER"),
        )

    return Recommendation(
        recommendation_type=RecommendationType.STANDARD_TO_IA,
        bucket=group.bucket,
        prefix=group.prefix,
        reason=(
            "Objects are >= 30 days old, >= 128 KiB, and show low access evidence; "
            "candidate for STANDARD_IA."
        ),
        risk=RiskLevel.MEDIUM,
        requires_approval=True,
        evidence_refs=("inventory:last_modified", "inventory:size", "storage-class-analysis:requests"),
        proposed_storage_class="STANDARD_IA",
        proposed_rule=_build_transition_rule(group.prefix, STANDARD_IA_MIN_DAYS, "STANDARD_IA"),
    )


def _build_transition_rule(prefix: str, days: int, storage_class: str) -> dict:
    rule_filter = (
        {"And": {"Prefix": prefix, "ObjectSizeGreaterThan": MIN_TRANSITION_SIZE_BYTES}}
        if prefix
        else {"ObjectSizeGreaterThan": MIN_TRANSITION_SIZE_BYTES}
    )
    return {
        "ID": _rule_slug(prefix, f"to-{storage_class.lower().replace('_', '-')}"),
        "Status": "Enabled",
        "Filter": rule_filter,
        "Transitions": [{"Days": days, "StorageClass": storage_class}],
    }
