"""Lambda handler: generate_report — persists recommendation.json & .md to ReportBucket with SSE-S3."""

from __future__ import annotations

import json
import logging
from typing import Any

import boto3

from lifecycle_advisor.config import AdvisorConfig, load_config
from lifecycle_advisor.observability import emit_metric, track_failures
from lifecycle_advisor.reporting.report_renderer import (
    build_recommendation_report,
    render_markdown_report,
    render_sns_notification,
)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def persist_scan_report(
    event: dict[str, Any],
    *,
    s3_client: Any | None = None,
    config: AdvisorConfig | None = None,
) -> dict[str, Any]:
    """Render, schema-validate, and upload JSON + Markdown reports under ReportBucket/reports/<scan_id>/."""
    cfg = config or load_config()
    client = s3_client or boto3.client("s3", region_name=cfg.region)
    report_bucket = cfg.report_bucket_name

    rule_eval = event.get("rule_evaluation") or {}
    bundle = event.get("evidence_bundle") or rule_eval.get("evidence_bundle") or {}
    scan_id = str(
        event.get("scan_id")
        or rule_eval.get("scan_id")
        or bundle.get("scan_id")
        or "scan-unknown"
    )

    report_key = f"reports/{scan_id}/recommendation.json"
    markdown_key = f"reports/{scan_id}/recommendation.md"

    report = build_recommendation_report(
        event,
        markdown_report_key=markdown_key,
    )
    markdown_text = render_markdown_report(report)
    sns_subject, sns_message = render_sns_notification(
        report,
        report_bucket=report_bucket,
        report_key=report_key,
    )

    client.put_object(
        Bucket=report_bucket,
        Key=report_key,
        Body=json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8"),
        ContentType="application/json",
        ServerSideEncryption="AES256",
    )
    client.put_object(
        Bucket=report_bucket,
        Key=markdown_key,
        Body=markdown_text.encode("utf-8"),
        ContentType="text/markdown; charset=utf-8",
        ServerSideEncryption="AES256",
    )

    logger.info(
        json.dumps(
            {
                "event": "report_persisted",
                "scan_id": scan_id,
                "report_bucket": report_bucket,
                "report_key": report_key,
                "markdown_report_key": markdown_key,
                "decision": report["decision"],
                "validation_status": report["validation_status"],
            }
        )
    )

    return {
        "scan_id": scan_id,
        "bucket": report["source"]["bucket"],
        "decision": report["decision"],
        "rule_engine_decision": report["rule_engine_decision"],
        "validation_status": report["validation_status"],
        "report_bucket": report_bucket,
        "report_key": report_key,
        "markdown_report_key": markdown_key,
        "report_s3_uri": f"s3://{report_bucket}/{report_key}",
        "sns_subject": sns_subject,
        "sns_message": sns_message,
        "report": report,
    }


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for GenerateReport and ReportStale states."""
    result = persist_scan_report(event)
    emit_metric("ScansSucceeded", scan_id=result["scan_id"], decision=result["decision"])
    return result
