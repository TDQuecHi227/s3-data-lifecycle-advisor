"""Lambda handler to normalize Athena/S3 metadata into schemas/evidence-bundle.json."""

import json
from pathlib import Path
from typing import Any

from jsonschema import validate

from lifecycle_advisor.policies.redaction import redact_evidence_bundle

_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "evidence-bundle.json"


def _load_schema() -> dict[str, Any]:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def _to_int_or_none(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def normalize_event(event: dict[str, Any]) -> dict[str, Any]:
    """Build, validate, and redact an EvidenceBundle dictionary from upstream Step Functions input."""
    bucket = event["bucket"]
    raw_groups = event.get("object_groups") or event.get("athena_results") or []

    normalized_groups: list[dict[str, Any]] = []
    for row in raw_groups:
        group: dict[str, Any] = {
            "bucket": row.get("bucket", bucket),
            "prefix": str(row.get("prefix", "")),
            "object_count": int(row["object_count"]),
            "total_bytes": int(row["total_bytes"]),
            "min_size": int(row["min_size"]),
            "current_storage_class": str(row.get("current_storage_class", "STANDARD")),
            "oldest_last_modified": str(row["oldest_last_modified"]),
            "access_requests": _to_int_or_none(row.get("access_requests")),
            "retrieved_bytes": _to_int_or_none(row.get("retrieved_bytes")),
            "has_object_lock": bool(row.get("has_object_lock", False)),
            "has_legal_hold": bool(row.get("has_legal_hold", False)),
        }
        if "expected_retention_days" in row and row["expected_retention_days"] is not None:
            group["expected_retention_days"] = int(row["expected_retention_days"])
        normalized_groups.append(group)

    raw_freshness = event.get("freshness", {})
    freshness = {
        "status": str(raw_freshness.get("status", "STALE")),
        "age_hours": float(raw_freshness.get("age_hours", 0.0)),
        "max_allowed_hours": float(raw_freshness.get("max_allowed_hours", 48)),
    }

    bundle: dict[str, Any] = {
        "scan_id": str(event["scan_id"]),
        "bucket": str(bucket),
        "inventory_generated_at": str(event["inventory_generated_at"]),
        "freshness": freshness,
        "versioning_enabled": bool(event.get("versioning_enabled", False)),
        "noncurrent_version_count": int(event.get("noncurrent_version_count", 0)),
        "noncurrent_total_bytes": int(event.get("noncurrent_total_bytes", 0)),
        "multipart_uploads_pending": int(event.get("multipart_uploads_pending", 0)),
        "lifecycle_rules": list(event.get("lifecycle_rules", [])),
        "object_groups": normalized_groups,
    }

    sanitized = redact_evidence_bundle(bundle)
    validate(instance=sanitized, schema=_load_schema())
    return sanitized


def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for NormalizeEvidence state."""
    return normalize_event(event)
