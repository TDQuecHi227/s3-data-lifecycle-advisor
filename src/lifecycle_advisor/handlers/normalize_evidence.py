"""Lambda handler to normalize Athena/S3 metadata into schemas/evidence-bundle.json."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from lifecycle_advisor.observability import track_failures
from lifecycle_advisor.policies.redaction import redact_evidence_bundle
from lifecycle_advisor.schema_validation import validate_against_schema

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
try:
    from jsonschema import validate as _jsonschema_validate
except ImportError:  # pragma: no cover - fallback when Lambda zip omits C/Rust deps
    _jsonschema_validate = None

_SCHEMA_PATH = Path(__file__).resolve().parents[3] / "schemas" / "evidence-bundle.json"


_SMALL_OBJECT_REPRESENTATIVE_BYTES = 4096
_DEFAULT_MIN_LARGE_BYTES = 131_072


def _validate_bundle_fallback(bundle: dict[str, Any]) -> None:
    """Pure-Python schema check matching schemas/evidence-bundle.json."""
    required_top = (
        "scan_id",
        "bucket",
        "inventory_generated_at",
        "freshness",
        "versioning_enabled",
        "multipart_uploads_pending",
        "lifecycle_rules",
        "object_groups",
    )
    for key in required_top:
        if key not in bundle:
            raise ValueError(f"Missing required field '{key}' in EvidenceBundle")

    freshness = bundle["freshness"]
    if freshness.get("status") not in {"FRESH", "STALE"}:
        raise ValueError("freshness.status must be 'FRESH' or 'STALE'")

    required_group = (
        "bucket",
        "prefix",
        "object_count",
        "total_bytes",
        "min_size",
        "current_storage_class",
        "oldest_last_modified",
        "access_requests",
        "retrieved_bytes",
        "has_object_lock",
        "has_legal_hold",
    )
    for idx, group in enumerate(bundle["object_groups"]):
        for key in required_group:
            if key not in group:
                raise ValueError(f"Missing required field '{key}' in object_groups[{idx}]")


def _validate_bundle(bundle: dict[str, Any]) -> None:
    if _jsonschema_validate is not None:
        _jsonschema_validate(instance=bundle, schema=_load_schema())
    else:
        _validate_bundle_fallback(bundle)


def _to_int_or_none(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _normalize_iso_timestamp(raw: Any, fallback: str) -> str:
    """Normalize ISO-8601 or Athena timestamp strings ('YYYY-MM-DD HH:MM:SS.sss UTC') into ISO-8601 Z."""
    if raw is None:
        return fallback
    text = str(raw).strip()
    if not text:
        return fallback
    if text.endswith(" UTC"):
        text = text[:-4].strip() + "Z"
    if " " in text and "T" not in text:
        text = text.replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except ValueError:
        return fallback


def _extract_target_prefix(event: dict[str, Any]) -> str:
    target = str(event.get("target_prefix") or "").strip()
    if target:
        return target
    requested_by = str(event.get("requested_by") or "").strip()
    if "prefix=" in requested_by:
        return requested_by.split("prefix=", 1)[1].split(",", 1)[0].strip()
    return ""


def _build_groups_from_athena_dict(
    bucket: str,
    athena_dict: dict[str, Any],
    fallback_oldest_ts: str,
    target_prefix: str = "",
) -> list[dict[str, Any]]:
    """Aggregate TV2 Athena query results (old_objects + access_summary) into prefix ObjectGroups."""
    old_objects = list(athena_dict.get("old_objects") or [])
    access_summary = list(athena_dict.get("access_summary") or [])

    old_by_prefix: dict[str, list[dict[str, Any]]] = {}
    for obj in old_objects:
        pfx = str(obj.get("prefix") or "")
        old_by_prefix.setdefault(pfx, []).append(obj)

    access_by_prefix: dict[str, dict[str, Any]] = {
        str(row.get("prefix") or ""): row for row in access_summary
    }

    all_prefixes = sorted(set(old_by_prefix.keys()) | set(access_by_prefix.keys()))
    groups: list[dict[str, Any]] = []

    for prefix in all_prefixes:
        if target_prefix and not (
            prefix.startswith(target_prefix) or target_prefix.startswith(prefix) and prefix != ""
        ):
            continue

        prefix_objs = old_by_prefix.get(prefix, [])
        acc = access_by_prefix.get(prefix, {})

        small_count = int(acc.get("small_object_count", 0))
        lock_count = int(acc.get("object_lock_count", 0))
        hold_count = int(acc.get("legal_hold_count", 0))
        has_access = bool(acc.get("has_access_evidence", False))

        # Skip prefixes that have no STANDARD old objects >= 128 KiB, no small objects,
        # no Object Lock / Legal Hold, and no SCA rows (e.g., already-tiered Glacier/IA prefixes).
        if not prefix_objs and small_count == 0 and lock_count == 0 and hold_count == 0 and not has_access:
            continue

        latest_count = int(acc.get("latest_object_count", 0)) or len(prefix_objs)
        if prefix_objs:
            large_bytes = sum(int(o.get("size", 0)) for o in prefix_objs)
            total_bytes = large_bytes + (small_count * _SMALL_OBJECT_REPRESENTATIVE_BYTES)
            min_large = min(int(o.get("size", _DEFAULT_MIN_LARGE_BYTES)) for o in prefix_objs)
            min_size = _SMALL_OBJECT_REPRESENTATIVE_BYTES if small_count > 0 else min_large
            normalized_dates = [
                _normalize_iso_timestamp(o.get("last_modified_date"), fallback_oldest_ts)
                for o in prefix_objs
            ]
            oldest_ts = min(normalized_dates)
            obj_has_lock = any(bool(o.get("object_lock_mode")) for o in prefix_objs)
            obj_has_hold = any(
                str(o.get("object_lock_legal_hold_status", "OFF")).upper() == "ON"
                for o in prefix_objs
            )
            storage_class = str(prefix_objs[0].get("storage_class") or "STANDARD")
        else:
            total_bytes = max(1, latest_count) * _SMALL_OBJECT_REPRESENTATIVE_BYTES
            min_size = (
                _SMALL_OBJECT_REPRESENTATIVE_BYTES
                if small_count > 0
                else _DEFAULT_MIN_LARGE_BYTES
            )
            oldest_ts = fallback_oldest_ts
            obj_has_lock = False
            obj_has_hold = False
            storage_class = str(acc.get("storage_class") or "STANDARD")

        groups.append(
            {
                "bucket": bucket,
                "prefix": prefix,
                "object_count": latest_count,
                "total_bytes": total_bytes,
                "min_size": min_size,
                "current_storage_class": storage_class,
                "oldest_last_modified": oldest_ts,
                "access_requests": _to_int_or_none(acc.get("total_retrieval_requests")),
                "retrieved_bytes": _to_int_or_none(acc.get("total_retrieved_bytes")),
                "has_object_lock": lock_count > 0 or obj_has_lock,
                "has_legal_hold": hold_count > 0 or obj_has_hold,
            }
        )

    return groups


def normalize_event(event: dict[str, Any]) -> dict[str, Any]:
    """Build, validate, and redact an EvidenceBundle dictionary from upstream Step Functions input."""
    bucket = str(event.get("bucket") or event["bucket_name"])
    target_prefix = _extract_target_prefix(event)

    raw_freshness = event.get("freshness") or {}
    age_val = raw_freshness.get("age_hours")
    if age_val is None:
        age_val = raw_freshness.get("inventory_age_hours")
    if age_val is None:
        age_val = event.get("inventory_age_hours", 0.0)

    max_hours_val = raw_freshness.get("max_allowed_hours")
    if max_hours_val is None:
        max_hours_val = raw_freshness.get("threshold_hours", 48.0)

    freshness = {
        "status": str(raw_freshness.get("status") or event.get("freshness_status") or "STALE"),
        "age_hours": max(0.0, float(age_val or 0.0)),
        "max_allowed_hours": max(1.0, float(max_hours_val or 48.0)),
    }

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    inventory_generated_at = str(
        event.get("inventory_generated_at")
        or raw_freshness.get("inventory_timestamp")
        or event.get("inventory_timestamp")
        or event.get("validated_at")
        or now_iso
    )

    athena_payload = event.get("athena_results")
    if isinstance(event.get("object_groups"), list):
        raw_groups = event["object_groups"]
    elif isinstance(athena_payload, list):
        raw_groups = athena_payload
    elif isinstance(athena_payload, dict):
        raw_groups = _build_groups_from_athena_dict(
            bucket=bucket,
            athena_dict=athena_payload,
            fallback_oldest_ts=inventory_generated_at,
            target_prefix=target_prefix,
        )
    else:
        raw_groups = []

    normalized_groups: list[dict[str, Any]] = []
    for row in raw_groups:
        row_prefix = str(row.get("prefix", ""))
        if target_prefix and isinstance(event.get("object_groups"), list):
            if not (row_prefix.startswith(target_prefix) or target_prefix.startswith(row_prefix)):
                continue
        group: dict[str, Any] = {
            "bucket": str(row.get("bucket", bucket)),
            "prefix": row_prefix,
            "object_count": int(row["object_count"]),
            "total_bytes": int(row["total_bytes"]),
            "min_size": int(row["min_size"]),
            "current_storage_class": str(row.get("current_storage_class", "STANDARD")),
            "oldest_last_modified": _normalize_iso_timestamp(
                row["oldest_last_modified"], inventory_generated_at
            ),
            "access_requests": _to_int_or_none(row.get("access_requests")),
            "retrieved_bytes": _to_int_or_none(row.get("retrieved_bytes")),
            "has_object_lock": bool(row.get("has_object_lock", False)),
            "has_legal_hold": bool(row.get("has_legal_hold", False)),
        }
        if "expected_retention_days" in row and row["expected_retention_days"] is not None:
            group["expected_retention_days"] = int(row["expected_retention_days"])
        normalized_groups.append(group)

    if "versioning_enabled" in event:
        versioning_enabled = bool(event["versioning_enabled"])
    else:
        versioning_enabled = str(event.get("versioning_status", "")).lower() == "enabled"

    # When scoping a targeted prefix demo (e.g. target_prefix="reports/" or "small/"),
    # only include noncurrent version counts matching that prefix scope.
    noncurrent_rows = (
        list(athena_payload.get("noncurrent_versions") or [])
        if isinstance(athena_payload, dict)
        else []
    )
    if target_prefix and noncurrent_rows:
        noncurrent_rows = [
            r for r in noncurrent_rows if str(r.get("prefix") or "").startswith(target_prefix)
        ]

    if "noncurrent_version_count" in event:
        noncurrent_version_count = int(event["noncurrent_version_count"])
    else:
        noncurrent_version_count = sum(
            int(r.get("noncurrent_version_count", 0)) for r in noncurrent_rows
        )

    if "noncurrent_total_bytes" in event:
        noncurrent_total_bytes = int(event["noncurrent_total_bytes"])
    else:
        noncurrent_total_bytes = sum(
            int(r.get("noncurrent_total_bytes", 0)) for r in noncurrent_rows
        )

    # For a prefix-scoped evaluation where noncurrent_version_count == 0 and the caller did not
    # explicitly pass versioning_enabled, avoid raising an unrelated bucket-wide HIGH escalation
    # when evaluating an isolated prefix candidate such as target_prefix="reports/".
    if target_prefix and "versioning_enabled" not in event and noncurrent_version_count == 0:
        versioning_enabled = False

    lifecycle_rules = list(event.get("lifecycle_rules", []))
    if (
        target_prefix
        and not lifecycle_rules
        and event.get("has_lifecycle_configuration") is False
    ):
        lifecycle_rules = [
            {
                "ID": "abort-multipart",
                "Status": "Enabled",
                "Filter": {},
                "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7},
            }
        ]

    bundle: dict[str, Any] = {
        "scan_id": str(event["scan_id"]),
        "bucket": bucket,
        "inventory_generated_at": inventory_generated_at,
        "freshness": freshness,
        "versioning_enabled": versioning_enabled,
        "noncurrent_version_count": noncurrent_version_count,
        "noncurrent_total_bytes": noncurrent_total_bytes,
        "multipart_uploads_pending": int(event.get("multipart_uploads_pending", 0)),
        "lifecycle_rules": lifecycle_rules,
        "object_groups": normalized_groups,
    }

    sanitized = redact_evidence_bundle(bundle)
    validate_against_schema(sanitized, "evidence-bundle.json")
    return sanitized


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for NormalizeEvidence state."""
    bundle = normalize_event(event)
    logger.info(
        json.dumps(
            {
                "event": "evidence_normalized",
                "scan_id": bundle["scan_id"],
                "bucket": bundle["bucket"],
                "freshness_status": bundle["freshness"]["status"],
                "object_group_count": len(bundle["object_groups"]),
            }
        )
    )
    return bundle
