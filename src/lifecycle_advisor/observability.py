"""CloudWatch custom metrics via Embedded Metric Format (EMF).

Each metric is one JSON line on stdout; CloudWatch Logs turns it into a metric in the
``S3DataLifecycleAdvisor`` namespace. No extra IAM permission or API call is needed, and
a metrics problem can never break a scan.
"""
from __future__ import annotations

import functools
import json
import os
import time
from typing import Any, Callable

NAMESPACE = "S3DataLifecycleAdvisor"

METRIC_NAMES = (
    "ScansStarted",
    "ScansSucceeded",
    "ScansFailed",
    "InventoryStaleCount",
    "RecommendationsGenerated",
    "RecommendationsEscalated",
    "AdvisorSchemaFailures",
    "AthenaQueryFailures",
    "BedrockThrottles",
    "LifecycleConflictsDetected",
)


def emit_metric(name: str, value: float = 1, **properties: Any) -> None:
    """Emit one EMF count metric. ``properties`` are searchable log fields, not dimensions."""
    if name not in METRIC_NAMES:
        raise ValueError(f"Unknown metric {name!r}")
    if os.environ.get("METRICS_ENABLED", "true").lower() == "false":
        return
    try:
        record = {
            "_aws": {
                "Timestamp": int(time.time() * 1000),
                "CloudWatchMetrics": [
                    {"Namespace": NAMESPACE, "Dimensions": [[]], "Metrics": [{"Name": name, "Unit": "Count"}]}
                ],
            },
            name: value,
            "event": "metric",
            **{k: v for k, v in properties.items() if v is not None},
        }
        print(json.dumps(record, default=str), flush=True)
    except Exception:  # pragma: no cover - never let telemetry break a scan
        pass


def track_failures(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Handler decorator: emit ScansFailed (with stage name) then re-raise any exception."""

    @functools.wraps(fn)
    def wrapper(event: Any, context: Any = None) -> Any:
        try:
            return fn(event, context)
        except Exception as exc:
            scan_id = event.get("scan_id") if isinstance(event, dict) else None
            emit_metric("ScansFailed", stage=fn.__module__.rsplit(".", 1)[-1], error=type(exc).__name__, scan_id=scan_id)
            raise

    return wrapper
