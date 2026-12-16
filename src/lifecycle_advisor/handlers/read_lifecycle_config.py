"""Lambda handler: read_lifecycle_config — reads S3 lifecycle, versioning, and Object Lock safely."""

from __future__ import annotations

import json
import logging
from typing import Any

from lifecycle_advisor.adapters.s3 import S3Adapter
from lifecycle_advisor.config import AdvisorConfig, load_config
from lifecycle_advisor.observability import emit_metric, track_failures

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def read_bucket_lifecycle(
    event: dict[str, Any],
    *,
    s3_adapter: S3Adapter | None = None,
    config: AdvisorConfig | None = None,
) -> dict[str, Any]:
    """Read existing lifecycle rules (returning [] on NoSuchLifecycleConfiguration) and bucket metadata."""
    cfg = config or load_config()
    adapter = s3_adapter or S3Adapter(region_name=cfg.region)

    bucket_name = event["bucket_name"]
    inline_rules = event.get("lifecycle_rules_override")
    fixture_key = event.get("lifecycle_fixture_key")

    if inline_rules is not None:
        lifecycle_rules = list(inline_rules)
        has_lifecycle = len(lifecycle_rules) > 0
        lifecycle_source = "input_override"
    elif fixture_key:
        inventory_bucket = event.get("inventory_bucket", cfg.inventory_bucket_name)
        fixture_payload = adapter.read_json_object(inventory_bucket, fixture_key)
        lifecycle_rules = list(fixture_payload.get("Rules", []))
        has_lifecycle = len(lifecycle_rules) > 0
        lifecycle_source = f"s3://{inventory_bucket}/{fixture_key}"
    else:
        lifecycle_rules, has_lifecycle = adapter.get_bucket_lifecycle_rules(bucket_name)
        lifecycle_source = f"s3://{bucket_name}"

    versioning_status = adapter.get_bucket_versioning_status(bucket_name)
    object_lock_configuration = adapter.get_object_lock_configuration(bucket_name)

    output = dict(event)
    output["lifecycle_rules"] = lifecycle_rules
    output["has_lifecycle_configuration"] = has_lifecycle
    output["lifecycle_source"] = lifecycle_source
    output["versioning_status"] = versioning_status
    output["object_lock_configuration"] = object_lock_configuration
    return output


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for ReadLifecycleConfig."""
    result = read_bucket_lifecycle(event)
    logger.info(
        json.dumps(
            {
                "event": "lifecycle_config_read",
                "scan_id": result.get("scan_id"),
                "bucket_name": result.get("bucket_name"),
                "rule_count": len(result["lifecycle_rules"]),
                "has_lifecycle_configuration": result["has_lifecycle_configuration"],
                "versioning_status": result["versioning_status"],
            }
        )
    )
    return result
