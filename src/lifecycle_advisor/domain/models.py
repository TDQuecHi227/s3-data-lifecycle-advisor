"""Immutable domain dataclasses for S3 Data Lifecycle Advisor."""

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from lifecycle_advisor.domain.enums import RecommendationType, RiskLevel


@dataclass(frozen=True)
class ObjectGroup:
    bucket: str
    prefix: str
    object_count: int
    total_bytes: int
    min_size: int
    current_storage_class: str
    oldest_last_modified: datetime
    access_requests: int | None
    retrieved_bytes: int | None
    has_object_lock: bool
    has_legal_hold: bool = False
    expected_retention_days: int | None = None


@dataclass(frozen=True)
class Recommendation:
    recommendation_type: RecommendationType
    bucket: str
    prefix: str
    reason: str
    risk: RiskLevel
    requires_approval: bool
    evidence_refs: tuple[str, ...]
    proposed_storage_class: str | None = None
    proposed_rule: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["recommendation_type"] = str(self.recommendation_type)
        data["risk"] = str(self.risk)
        data["evidence_refs"] = list(self.evidence_refs)
        return data
