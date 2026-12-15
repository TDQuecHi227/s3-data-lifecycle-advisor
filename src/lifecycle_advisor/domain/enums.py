"""Domain enumerations for S3 Data Lifecycle Advisor."""

from enum import Enum

try:
    from enum import StrEnum
except ImportError:  # Python 3.10 compatibility (pyproject.toml requires >=3.10)

    class StrEnum(str, Enum):
        def __str__(self) -> str:
            return str(self.value)


class RecommendationType(StrEnum):
    MISSING_LIFECYCLE = "MISSING_LIFECYCLE"
    STANDARD_TO_IA = "STANDARD_TO_IA"
    STANDARD_TO_INTELLIGENT_TIERING = "STANDARD_TO_INTELLIGENT_TIERING"
    STANDARD_TO_GLACIER = "STANDARD_TO_GLACIER"
    STANDARD_TO_DEEP_ARCHIVE = "STANDARD_TO_DEEP_ARCHIVE"
    ABORT_MULTIPART = "ABORT_MULTIPART"
    NONCURRENT_VERSION_POLICY = "NONCURRENT_VERSION_POLICY"
    LIFECYCLE_CONFLICT = "LIFECYCLE_CONFLICT"
    NO_ACTION = "NO_ACTION"
    NEEDS_EVIDENCE = "NEEDS_EVIDENCE"


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class FreshnessStatus(StrEnum):
    FRESH = "FRESH"
    STALE = "STALE"


class AdvisorDecision(StrEnum):
    RECOMMEND = "RECOMMEND"
    ESCALATE = "ESCALATE"
    REJECT = "REJECT"
