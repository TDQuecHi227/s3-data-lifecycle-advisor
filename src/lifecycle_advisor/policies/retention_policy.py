"""Bucket-level governance checks: missing lifecycle, abort multipart, noncurrent versions."""

from typing import Any

from lifecycle_advisor.domain.enums import RecommendationType, RiskLevel
from lifecycle_advisor.domain.models import Recommendation


def _has_abort_multipart_rule(rules: list[dict[str, Any]]) -> bool:
    return any(
        r.get("Status") == "Enabled" and "AbortIncompleteMultipartUpload" in r
        for r in rules
    )


def _has_noncurrent_rule(rules: list[dict[str, Any]]) -> bool:
    return any(
        r.get("Status") == "Enabled"
        and ("NoncurrentVersionTransitions" in r or "NoncurrentVersionExpiration" in r)
        for r in rules
    )


def evaluate_bucket_governance(
    bucket: str,
    lifecycle_rules: list[dict[str, Any]],
    versioning_enabled: bool,
    noncurrent_version_count: int = 0,
    multipart_uploads_pending: int = 0,
) -> list[Recommendation]:
    """Check bucket-wide lifecycle hygiene without recommending destructive auto-deletes."""
    findings: list[Recommendation] = []

    if not lifecycle_rules:
        findings.append(
            Recommendation(
                recommendation_type=RecommendationType.MISSING_LIFECYCLE,
                bucket=bucket,
                prefix="",
                reason=f"Bucket '{bucket}' has no Lifecycle Configuration.",
                risk=RiskLevel.MEDIUM,
                requires_approval=True,
                evidence_refs=("s3:get_bucket_lifecycle_configuration",),
            )
        )

    if not _has_abort_multipart_rule(lifecycle_rules) and (
        not lifecycle_rules or multipart_uploads_pending > 0
    ):
        findings.append(
            Recommendation(
                recommendation_type=RecommendationType.ABORT_MULTIPART,
                bucket=bucket,
                prefix="",
                reason=(
                    "No enabled AbortIncompleteMultipartUpload rule found"
                    + (f" ({multipart_uploads_pending} pending uploads)." if multipart_uploads_pending else ".")
                ),
                risk=RiskLevel.LOW,
                requires_approval=True,
                evidence_refs=("s3:get_bucket_lifecycle_configuration",),
                proposed_rule={
                    "ID": "abort-incomplete-multipart-uploads",
                    "Status": "Enabled",
                    "Filter": {},
                    "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
                },
            )
        )

    if versioning_enabled and not _has_noncurrent_rule(lifecycle_rules):
        findings.append(
            Recommendation(
                recommendation_type=RecommendationType.NONCURRENT_VERSION_POLICY,
                bucket=bucket,
                prefix="",
                reason=(
                    f"Versioning is enabled (noncurrent versions: {noncurrent_version_count}) "
                    "without a NoncurrentVersion transition/expiration policy."
                ),
                risk=RiskLevel.HIGH,
                requires_approval=True,
                evidence_refs=("s3:get_bucket_versioning", "s3:get_bucket_lifecycle_configuration"),
                proposed_rule={
                    "ID": "noncurrent-version-retention",
                    "Status": "Enabled",
                    "Filter": {},
                    "NoncurrentVersionTransitions": [
                        {"NoncurrentDays": 30, "StorageClass": "STANDARD_IA"}
                    ],
                    "NoncurrentVersionExpiration": {
                        "NoncurrentDays": 365,
                        "NewerNoncurrentVersions": 5,
                    },
                },
            )
        )

    return findings
