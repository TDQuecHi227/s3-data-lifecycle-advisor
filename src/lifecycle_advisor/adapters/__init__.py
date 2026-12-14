"""AWS service adapters for S3, Glue, and Athena."""

from lifecycle_advisor.adapters.athena import (
    AthenaAdapter,
    AthenaQueryError,
    AthenaQueryResult,
    AthenaQueryTimeoutError,
    UnsafeQueryError,
    assert_safe_query,
)
from lifecycle_advisor.adapters.glue import GlueAdapter
from lifecycle_advisor.adapters.s3 import S3Adapter

__all__ = [
    "AthenaAdapter",
    "AthenaQueryError",
    "AthenaQueryResult",
    "AthenaQueryTimeoutError",
    "GlueAdapter",
    "S3Adapter",
    "UnsafeQueryError",
    "assert_safe_query",
]
