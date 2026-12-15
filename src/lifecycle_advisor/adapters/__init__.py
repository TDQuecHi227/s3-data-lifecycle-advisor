"""AWS service adapters for S3, Glue, Athena, Bedrock, and SNS."""

from lifecycle_advisor.adapters.athena import (
    AthenaAdapter,
    AthenaQueryError,
    AthenaQueryResult,
    AthenaQueryTimeoutError,
    UnsafeQueryError,
    assert_safe_query,
)
from lifecycle_advisor.adapters.bedrock import (
    BedrockAdapter,
    BedrockAdvisorError,
    BedrockAdvisorResponse,
    BedrockThrottlingError,
    build_advisor_prompts,
)
from lifecycle_advisor.adapters.glue import GlueAdapter
from lifecycle_advisor.adapters.s3 import S3Adapter
from lifecycle_advisor.adapters.sns import SnsAdapter

__all__ = [
    "AthenaAdapter",
    "AthenaQueryError",
    "AthenaQueryResult",
    "AthenaQueryTimeoutError",
    "BedrockAdapter",
    "BedrockAdvisorError",
    "BedrockAdvisorResponse",
    "BedrockThrottlingError",
    "GlueAdapter",
    "S3Adapter",
    "SnsAdapter",
    "UnsafeQueryError",
    "assert_safe_query",
    "build_advisor_prompts",
]
