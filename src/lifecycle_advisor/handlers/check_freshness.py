"""Lambda handler: check_freshness — computes inventory_age_hours and marks FRESH (<= 48h) or STALE (> 48h)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from lifecycle_advisor.adapters.s3 import S3Adapter
from lifecycle_advisor.config import AdvisorConfig, load_config
from lifecycle_advisor.observability import emit_metric, track_failures

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def evaluate_freshness(
    event: dict[str, Any],
    *,
    s3_adapter: S3Adapter | None = None,
    config: AdvisorConfig | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Check whether inventory evidence is FRESH (<= threshold) or STALE (> threshold)."""
    cfg = config or load_config()
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    threshold_hours = cfg.freshness_threshold_hours

    inventory_dt: datetime | None = None
    inventory_source: str | None = None

    override_ts = event.get("inventory_timestamp")
    if override_ts:
        inventory_dt = datetime.fromisoformat(str(override_ts).replace("Z", "+00:00")).astimezone(
            timezone.utc
        )
        inventory_source = "input_override"
    else:
        adapter = s3_adapter or S3Adapter(region_name=cfg.region)
        inventory_bucket = event.get("inventory_bucket", cfg.inventory_bucket_name)
        inventory_prefix = event.get("inventory_prefix", cfg.inventory_prefix)
        inventory_dt, inventory_source = adapter.get_latest_inventory_timestamp(
            inventory_bucket=inventory_bucket,
            prefix=inventory_prefix,
        )

    if inventory_dt is None:
        freshness_status = "STALE"
        inventory_age_hours: float | None = None
        inventory_ts_str: str | None = None
        reason = "No inventory objects or manifest found at configured inventory prefix."
    else:
        age_seconds = max(0.0, (now - inventory_dt).total_seconds())
        inventory_age_hours = round(age_seconds / 3600.0, 2)
        inventory_ts_str = inventory_dt.isoformat().replace("+00:00", "Z")
        if inventory_age_hours <= threshold_hours:
            freshness_status = "FRESH"
            reason = f"Inventory age ({inventory_age_hours}h) is within {threshold_hours}h threshold."
        else:
            freshness_status = "STALE"
            reason = f"Inventory age ({inventory_age_hours}h) exceeds {threshold_hours}h threshold."

    freshness_detail = {
        "status": freshness_status,
        "inventory_timestamp": inventory_ts_str,
        "inventory_age_hours": inventory_age_hours,
        "threshold_hours": threshold_hours,
        "inventory_source": inventory_source,
        "checked_at": now.isoformat().replace("+00:00", "Z"),
        "reason": reason,
    }

    output = dict(event)
    output["freshness"] = freshness_detail
    output["freshness_status"] = freshness_status
    output["inventory_age_hours"] = inventory_age_hours
    return output


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for CheckFreshness."""
    result = evaluate_freshness(event)
    if result["freshness_status"] == "STALE":
        emit_metric("InventoryStaleCount", scan_id=result.get("scan_id"))
    logger.info(
        json.dumps(
            {
                "event": "freshness_checked",
                "scan_id": result.get("scan_id"),
                "bucket_name": result.get("bucket_name"),
                "freshness_status": result["freshness_status"],
                "inventory_age_hours": result["inventory_age_hours"],
            }
        )
    )
    return result
