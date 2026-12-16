"""Lambda handler: validate_input — validates scan input against schemas/scan-input.json and ALLOWED_BUCKETS."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from lifecycle_advisor.config import AdvisorConfig, load_config
from lifecycle_advisor.observability import emit_metric, track_failures

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_BUCKET_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$")
_ALLOWED_KEYS = frozenset(
    {
        "scan_id",
        "bucket_name",
        "inventory_bucket",
        "inventory_prefix",
        "inventory_format",
        "inventory_timestamp",
        "lifecycle_fixture_key",
        "target_prefix",
        "dry_run",
        "requested_by",
    }
)
_ALLOWED_FORMATS = frozenset({"parquet", "csv"})


class InputValidationError(ValueError):
    """Raised when scan input fails schema validation or bucket allow-list checks."""


def _validate_iso_timestamp(value: str, field_name: str) -> str:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InputValidationError(
            f"Field '{field_name}' must be a valid ISO-8601 timestamp: {value!r}"
        ) from exc
    return value


def validate_scan_input(
    event: dict[str, Any],
    *,
    config: AdvisorConfig | None = None,
) -> dict[str, Any]:
    """Validate and normalize scan input according to schemas/scan-input.json."""
    if not isinstance(event, dict):
        raise InputValidationError("Event payload must be a JSON object.")

    unknown_keys = sorted(set(event.keys()) - _ALLOWED_KEYS)
    if unknown_keys:
        raise InputValidationError(
            f"Unexpected input properties (additionalProperties=false): {unknown_keys}"
        )

    cfg = config or load_config()

    bucket_name = event.get("bucket_name")
    if not isinstance(bucket_name, str) or not _BUCKET_PATTERN.match(bucket_name):
        raise InputValidationError(
            "Field 'bucket_name' is required and must be a valid S3 bucket name."
        )

    if cfg.allowed_buckets and bucket_name not in cfg.allowed_buckets:
        raise InputValidationError(
            f"Bucket '{bucket_name}' is not in ALLOWED_BUCKETS."
        )

    inventory_bucket = event.get("inventory_bucket", cfg.inventory_bucket_name)
    if not isinstance(inventory_bucket, str) or not _BUCKET_PATTERN.match(inventory_bucket):
        raise InputValidationError(
            "Field 'inventory_bucket' must be a valid S3 bucket name."
        )

    inventory_prefix = event.get("inventory_prefix", cfg.inventory_prefix)
    if not isinstance(inventory_prefix, str) or len(inventory_prefix) > 512:
        raise InputValidationError("Field 'inventory_prefix' must be a string (<= 512 chars).")

    inventory_format = event.get("inventory_format", "parquet")
    if not isinstance(inventory_format, str) or inventory_format not in _ALLOWED_FORMATS:
        raise InputValidationError(
            f"Field 'inventory_format' must be one of {sorted(_ALLOWED_FORMATS)}."
        )

    dry_run = event.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise InputValidationError("Field 'dry_run' must be a boolean.")
    if not dry_run:
        raise InputValidationError(
            "Advisor is strictly read-only; 'dry_run' cannot be set to false."
        )

    scan_id = event.get("scan_id")
    if scan_id is None:
        scan_id = f"scan-{uuid.uuid4().hex[:12]}"
    elif not isinstance(scan_id, str) or not (1 <= len(scan_id) <= 128):
        raise InputValidationError("Field 'scan_id' must be a non-empty string (<= 128 chars).")

    normalized: dict[str, Any] = {
        "scan_id": scan_id,
        "bucket_name": bucket_name,
        "inventory_bucket": inventory_bucket,
        "inventory_prefix": inventory_prefix,
        "inventory_format": inventory_format,
        "dry_run": True,
        "validated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }

    if "inventory_timestamp" in event:
        ts = event["inventory_timestamp"]
        if not isinstance(ts, str):
            raise InputValidationError("Field 'inventory_timestamp' must be an ISO-8601 string.")
        normalized["inventory_timestamp"] = _validate_iso_timestamp(ts, "inventory_timestamp")

    if "lifecycle_fixture_key" in event:
        fixture_key = event["lifecycle_fixture_key"]
        if not isinstance(fixture_key, str) or not (1 <= len(fixture_key) <= 512):
            raise InputValidationError(
                "Field 'lifecycle_fixture_key' must be a non-empty string (<= 512 chars)."
            )
        normalized["lifecycle_fixture_key"] = fixture_key

    if "target_prefix" in event:
        target_prefix = event["target_prefix"]
        if not isinstance(target_prefix, str) or len(target_prefix) > 256:
            raise InputValidationError(
                "Field 'target_prefix' must be a string (<= 256 chars)."
            )
        normalized["target_prefix"] = target_prefix

    if "requested_by" in event:
        requested_by = event["requested_by"]
        if not isinstance(requested_by, str) or len(requested_by) > 128:
            raise InputValidationError("Field 'requested_by' must be a string (<= 128 chars).")
        normalized["requested_by"] = requested_by

    return normalized


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for ValidateInput."""
    emit_metric("ScansStarted")
    result = validate_scan_input(event)
    logger.info(
        json.dumps(
            {
                "event": "input_validated",
                "scan_id": result["scan_id"],
                "bucket_name": result["bucket_name"],
                "inventory_format": result["inventory_format"],
            }
        )
    )
    return result
