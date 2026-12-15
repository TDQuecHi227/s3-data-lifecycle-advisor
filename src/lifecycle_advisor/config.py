"""Runtime configuration helpers for S3 Data Lifecycle Advisor Lambdas."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_REGION = "us-east-1"
DEFAULT_SOURCE_BUCKET = "storagestack-sourcebucketddd2130a-jwlvtkenmno2"
DEFAULT_INVENTORY_BUCKET = "storagestack-inventorybucketa869b8cb-avjp9csg1wtb"
DEFAULT_QUERY_RESULTS_BUCKET = "storagestack-queryresultsbucketa33a3e24-erkccdblo22b"
DEFAULT_REPORT_BUCKET = "storagestack-reportbucket577f0fcd-lqpkwhavoozh"
DEFAULT_GLUE_DATABASE = "s3_lifecycle_advisor"
DEFAULT_ATHENA_WORKGROUP = "s3-lifecycle-advisor-workgroup"
DEFAULT_FRESHNESS_THRESHOLD_HOURS = 48.0
DEFAULT_ATHENA_TIMEOUT_SECONDS = 60
DEFAULT_INVENTORY_PREFIX = "fixtures/inventory-parquet/"
DEFAULT_BEDROCK_MODEL_ID = "global.amazon.ergo-1.0"
DEFAULT_BEDROCK_MAX_TOKENS = 4096
DEFAULT_BEDROCK_TIMEOUT_SECONDS = 45
DEFAULT_BEDROCK_MAX_RETRIES = 3


@dataclass(frozen=True)
class AdvisorConfig:
    region: str
    allowed_buckets: tuple[str, ...]
    source_bucket_name: str
    inventory_bucket_name: str
    query_results_bucket_name: str
    glue_database_name: str
    athena_workgroup_name: str
    freshness_threshold_hours: float
    athena_query_timeout_seconds: int
    inventory_prefix: str
    report_bucket_name: str = DEFAULT_REPORT_BUCKET
    bedrock_region: str = DEFAULT_REGION
    bedrock_model_id: str = DEFAULT_BEDROCK_MODEL_ID
    bedrock_max_tokens: int = DEFAULT_BEDROCK_MAX_TOKENS
    bedrock_timeout_seconds: int = DEFAULT_BEDROCK_TIMEOUT_SECONDS
    bedrock_max_retries: int = DEFAULT_BEDROCK_MAX_RETRIES
    sns_topic_arn: str = ""


def load_config() -> AdvisorConfig:
    raw_allowed = os.environ.get("ALLOWED_BUCKETS", DEFAULT_SOURCE_BUCKET)
    allowed_buckets = tuple(
        bucket.strip() for bucket in raw_allowed.split(",") if bucket.strip()
    )
    region = os.environ.get("AWS_REGION", DEFAULT_REGION)
    report_bucket = (
        os.environ.get("REPORT_BUCKET")
        or os.environ.get("REPORT_BUCKET_NAME")
        or DEFAULT_REPORT_BUCKET
    )
    return AdvisorConfig(
        region=region,
        allowed_buckets=allowed_buckets,
        source_bucket_name=os.environ.get("SOURCE_BUCKET_NAME", DEFAULT_SOURCE_BUCKET),
        inventory_bucket_name=os.environ.get("INVENTORY_BUCKET_NAME", DEFAULT_INVENTORY_BUCKET),
        query_results_bucket_name=os.environ.get(
            "QUERY_RESULTS_BUCKET_NAME", DEFAULT_QUERY_RESULTS_BUCKET
        ),
        glue_database_name=os.environ.get("GLUE_DATABASE_NAME", DEFAULT_GLUE_DATABASE),
        athena_workgroup_name=os.environ.get("ATHENA_WORKGROUP_NAME", DEFAULT_ATHENA_WORKGROUP),
        freshness_threshold_hours=float(
            os.environ.get("FRESHNESS_THRESHOLD_HOURS", str(DEFAULT_FRESHNESS_THRESHOLD_HOURS))
        ),
        athena_query_timeout_seconds=int(
            os.environ.get("ATHENA_QUERY_TIMEOUT_SECONDS", str(DEFAULT_ATHENA_TIMEOUT_SECONDS))
        ),
        inventory_prefix=os.environ.get("INVENTORY_PREFIX", DEFAULT_INVENTORY_PREFIX),
        report_bucket_name=report_bucket,
        bedrock_region=os.environ.get("BEDROCK_REGION", region),
        bedrock_model_id=os.environ.get("BEDROCK_MODEL_ID", DEFAULT_BEDROCK_MODEL_ID),
        bedrock_max_tokens=int(
            os.environ.get("BEDROCK_MAX_TOKENS", str(DEFAULT_BEDROCK_MAX_TOKENS))
        ),
        bedrock_timeout_seconds=int(
            os.environ.get("BEDROCK_TIMEOUT_SECONDS", str(DEFAULT_BEDROCK_TIMEOUT_SECONDS))
        ),
        bedrock_max_retries=int(
            os.environ.get("BEDROCK_MAX_RETRIES", str(DEFAULT_BEDROCK_MAX_RETRIES))
        ),
        sns_topic_arn=os.environ.get("SNS_TOPIC_ARN", ""),
    )
