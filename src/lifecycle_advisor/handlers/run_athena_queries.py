"""Lambda handler: run_athena_queries — executes TV2 analytics queries via Athena Workgroup."""

from __future__ import annotations

import json
import logging
from typing import Any

from lifecycle_advisor.adapters.athena import AthenaAdapter
from lifecycle_advisor.config import AdvisorConfig, load_config
from lifecycle_advisor.observability import emit_metric, track_failures
from lifecycle_advisor.sql_queries import (
    build_access_summary_sql,
    build_noncurrent_versions_sql,
    build_old_objects_sql,
    build_storage_by_class_sql,
    get_inventory_table_name,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _to_int(value: str | None, default: int = 0) -> int:
    if value is None or value == "":
        return default
    return int(float(value))


def _to_optional_int(value: str | None) -> int | None:
    if value is None or value == "":
        return None
    return int(float(value))


def _to_float(value: str | None, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    return float(value)


def _to_bool(value: str | None) -> bool:
    return (value or "").strip().lower() == "true"


def _parse_storage_by_class(rows: list[dict[str, str | None]]) -> list[dict[str, Any]]:
    return [
        {
            "storage_class": row.get("storage_class") or "UNKNOWN",
            "object_count": _to_int(row.get("object_count")),
            "total_bytes": _to_int(row.get("total_bytes")),
            "total_gib": _to_float(row.get("total_gib")),
        }
        for row in rows
    ]


def _parse_old_objects(rows: list[dict[str, str | None]]) -> list[dict[str, Any]]:
    return [
        {
            "prefix": row.get("prefix") or "",
            "key": row.get("key") or "",
            "size": _to_int(row.get("size")),
            "size_mib": _to_float(row.get("size_mib")),
            "last_modified_date": row.get("last_modified_date"),
            "age_days": _to_int(row.get("age_days")),
            "storage_class": row.get("storage_class") or "STANDARD",
            "object_lock_mode": row.get("object_lock_mode") or "",
            "object_lock_legal_hold_status": row.get("object_lock_legal_hold_status") or "OFF",
        }
        for row in rows
    ]


def _parse_noncurrent_versions(rows: list[dict[str, str | None]]) -> list[dict[str, Any]]:
    return [
        {
            "prefix": row.get("prefix") or "",
            "key": row.get("key") or "",
            "noncurrent_version_count": _to_int(row.get("noncurrent_version_count")),
            "noncurrent_total_bytes": _to_int(row.get("noncurrent_total_bytes")),
            "noncurrent_total_gib": _to_float(row.get("noncurrent_total_gib")),
            "oldest_noncurrent_date": row.get("oldest_noncurrent_date"),
            "newest_noncurrent_date": row.get("newest_noncurrent_date"),
        }
        for row in rows
    ]


def _parse_access_summary(rows: list[dict[str, str | None]]) -> list[dict[str, Any]]:
    return [
        {
            "prefix": row.get("prefix") or "",
            "configuration_id": row.get("configuration_id") or "none",
            "storage_class": row.get("storage_class") or "STANDARD",
            "latest_object_count": _to_int(row.get("latest_object_count")),
            "small_object_count": _to_int(row.get("small_object_count")),
            "object_lock_count": _to_int(row.get("object_lock_count")),
            "legal_hold_count": _to_int(row.get("legal_hold_count")),
            "total_retrieval_requests": _to_optional_int(row.get("total_retrieval_requests")),
            "total_retrieved_bytes": _to_optional_int(row.get("total_retrieved_bytes")),
            "has_access_evidence": _to_bool(row.get("has_access_evidence")),
        }
        for row in rows
    ]


def execute_analytics_queries(
    event: dict[str, Any],
    *,
    athena_adapter: AthenaAdapter | None = None,
    config: AdvisorConfig | None = None,
) -> dict[str, Any]:
    """Run all 4 analytics queries via Athena Workgroup and return normalized evidence inputs."""
    cfg = config or load_config()
    adapter = athena_adapter or AthenaAdapter(region_name=cfg.region)

    inventory_format = event.get("inventory_format", "parquet")
    inventory_table = get_inventory_table_name(inventory_format)

    queries = {
        "storage_by_class": build_storage_by_class_sql(cfg.glue_database_name, inventory_table),
        "old_objects": build_old_objects_sql(cfg.glue_database_name, inventory_table),
        "noncurrent_versions": build_noncurrent_versions_sql(
            cfg.glue_database_name, inventory_table
        ),
        "access_summary": build_access_summary_sql(cfg.glue_database_name, inventory_table),
    }

    parsers = {
        "storage_by_class": _parse_storage_by_class,
        "old_objects": _parse_old_objects,
        "noncurrent_versions": _parse_noncurrent_versions,
        "access_summary": _parse_access_summary,
    }

    query_ids: dict[str, str] = {}
    query_stats: dict[str, dict[str, int]] = {}
    parsed_results: dict[str, list[dict[str, Any]]] = {}

    for query_name, sql in queries.items():
        result = adapter.run_query(
            sql,
            database=cfg.glue_database_name,
            workgroup=cfg.athena_workgroup_name,
            timeout_seconds=cfg.athena_query_timeout_seconds,
        )
        query_ids[query_name] = result.query_execution_id
        query_stats[query_name] = {
            "data_scanned_bytes": result.data_scanned_bytes,
            "execution_time_ms": result.execution_time_ms,
            "row_count": len(result.rows),
        }
        parsed_results[query_name] = parsers[query_name](result.rows)

    output = dict(event)
    output["athena_query_id"] = query_ids["old_objects"]
    output["athena_query_ids"] = query_ids
    output["athena_results"] = parsed_results
    output["athena_query_stats"] = query_stats
    output["glue_database"] = cfg.glue_database_name
    output["athena_workgroup"] = cfg.athena_workgroup_name
    return output


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for RunAthenaQueries."""
    try:
        result = execute_analytics_queries(event)
    except Exception as exc:
        emit_metric("AthenaQueryFailures", scan_id=event.get("scan_id"), error=type(exc).__name__)
        raise
    logger.info(
        json.dumps(
            {
                "event": "athena_queries_completed",
                "scan_id": result.get("scan_id"),
                "bucket_name": result.get("bucket_name"),
                "athena_query_ids": result["athena_query_ids"],
                "athena_query_stats": result["athena_query_stats"],
            }
        )
    )
    return result
