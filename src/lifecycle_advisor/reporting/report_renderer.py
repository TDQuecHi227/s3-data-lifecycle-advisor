"""Render validated recommendation.json, Markdown summary, and operator SNS notification messages."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from lifecycle_advisor.config import DEFAULT_BEDROCK_MODEL_ID
from lifecycle_advisor.policies.storage_class_policy import MIN_TRANSITION_SIZE_BYTES, age_days
from lifecycle_advisor.schema_validation import validate_against_schema

_STANDARD_CAVEATS = (
    "S3 Inventory is scheduled and eventually consistent (not real-time).",
    "LastModifiedDate indicates object age, never last-read access frequency.",
    "Existing S3 Lifecycle Rules must be merged via diff, never overwritten blindly.",
    "Human operator approval is required; Advisor has zero destructive permissions.",
)

_STORAGE_CLASS_CAVEATS = {
    "STANDARD_IA": "S3 Standard-IA enforces a 30-day minimum storage duration, 128 KiB minimum billable object size, and per-GB retrieval fees.",
    "INTELLIGENT_TIERING": "S3 Intelligent-Tiering charges a monthly per-object monitoring/automation fee and does not auto-tier objects < 128 KiB.",
    "GLACIER": "S3 Glacier Flexible Retrieval enforces a 90-day minimum storage duration and minutes-to-hours restore latency.",
    "DEEP_ARCHIVE": "S3 Glacier Deep Archive enforces a 180-day minimum storage duration and hours-level restore latency.",
}


def _compute_group_lookup(object_groups: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {str(g.get("prefix", "")): g for g in object_groups}


def _safe_age_days(iso_str: str | None, now: datetime) -> int | None:
    if not iso_str:
        return None
    try:
        dt = datetime.fromisoformat(str(iso_str).replace("Z", "+00:00"))
        return age_days(dt, now=now)
    except ValueError:
        return None


def build_recommendation_report(
    event: dict[str, Any],
    *,
    markdown_report_key: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Build and schema-validate the canonical recommendation report matching schemas/recommendation.json."""
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    generated_at = now.isoformat().replace("+00:00", "Z")

    rule_eval = event.get("rule_evaluation") or {}
    bundle = event.get("evidence_bundle") or rule_eval.get("evidence_bundle") or {}

    scan_id = str(
        event.get("scan_id")
        or rule_eval.get("scan_id")
        or bundle.get("scan_id")
        or "scan-unknown"
    )
    bucket = str(
        event.get("bucket")
        or event.get("bucket_name")
        or rule_eval.get("bucket")
        or bundle.get("bucket")
        or "unknown-bucket"
    )

    raw_freshness = bundle.get("freshness") or event.get("freshness") or {}
    freshness_status = str(
        raw_freshness.get("status") or event.get("freshness_status") or "STALE"
    )
    age_hours_raw = (
        raw_freshness.get("age_hours")
        if "age_hours" in raw_freshness
        else raw_freshness.get("inventory_age_hours", event.get("inventory_age_hours"))
    )
    inventory_age_hours = float(age_hours_raw) if age_hours_raw is not None else None
    inventory_generated_at = (
        bundle.get("inventory_generated_at")
        or raw_freshness.get("inventory_timestamp")
        or event.get("inventory_timestamp")
    )

    is_stale_shortcut = freshness_status == "STALE" and not event.get("advisor")
    if is_stale_shortcut:
        decision = "STALE"
        rule_engine_decision = "STALE"
        validation_status = "SKIPPED_STALE"
        advisor_block = {
            "model_id": str(event.get("model_id") or DEFAULT_BEDROCK_MODEL_ID),
            "status": "SKIPPED",
            "output": None,
            "validation_error": None,
        }
    else:
        rule_engine_decision = str(
            event.get("rule_engine_decision")
            or rule_eval.get("decision")
            or event.get("decision")
            or "ESCALATE"
        )
        decision = str(event.get("decision") or rule_engine_decision)
        validation_status = str(event.get("validation_status") or "VALID")
        advisor_block = dict(
            event.get("advisor")
            or {
                "model_id": str(event.get("model_id") or DEFAULT_BEDROCK_MODEL_ID),
                "status": "SKIPPED",
                "output": None,
                "validation_error": None,
            }
        )

    object_groups = list(bundle.get("object_groups") or [])
    group_by_prefix = _compute_group_lookup(object_groups)

    athena_results = event.get("athena_results")
    if isinstance(athena_results, dict) and athena_results.get("storage_by_class"):
        total_objects = sum(
            int(r.get("object_count", 0)) for r in athena_results["storage_by_class"]
        )
        total_bytes = sum(
            int(r.get("total_bytes", 0)) for r in athena_results["storage_by_class"]
        )
    else:
        total_objects = sum(int(g.get("object_count", 0)) for g in object_groups)
        total_bytes = sum(int(g.get("total_bytes", 0)) for g in object_groups)

    has_any_sca = any(g.get("access_requests") is not None for g in object_groups)
    if freshness_status == "STALE":
        access_evidence_source = "skipped_stale"
    elif has_any_sca:
        access_evidence_source = "storage_class_analysis"
    else:
        access_evidence_source = "missing"

    raw_recs = list(
        event.get("recommendations")
        if "recommendations" in event
        else rule_eval.get("recommendations", [])
    )
    if is_stale_shortcut and not raw_recs:
        stale_reason = str(
            raw_freshness.get("reason")
            or "Inventory data is STALE (> 48h threshold); lifecycle transitions skipped for safety."
        )
        raw_recs = [
            {
                "recommendation_type": "NEEDS_EVIDENCE",
                "bucket": bucket,
                "prefix": "",
                "reason": stale_reason,
                "risk": "HIGH",
                "requires_approval": True,
                "evidence_refs": ["inventory:freshness"],
                "proposed_storage_class": None,
                "proposed_rule": None,
            }
        ]

    advisor_out = advisor_block.get("output") or {}
    default_confidence = str(advisor_out.get("confidence") or ("LOW" if is_stale_shortcut else "MEDIUM"))
    athena_query_ids = event.get("athena_query_ids") or {}

    formatted_recs: list[dict[str, Any]] = []
    for idx, rec in enumerate(raw_recs, start=1):
        prefix = str(rec.get("prefix") or "")
        grp = group_by_prefix.get(prefix, {})
        proposed_sc = rec.get("proposed_storage_class")
        rec_type = str(rec.get("recommendation_type") or rec.get("type") or "NEEDS_EVIDENCE")

        refs = [str(r) for r in rec.get("evidence_refs", []) if r]
        if athena_query_ids.get("old_objects"):
            athena_ref = f"athena://query/{athena_query_ids['old_objects']}"
            if athena_ref not in refs:
                refs.append(athena_ref)
        if not refs:
            refs = ["inventory:metadata"]

        caveats = list(_STANDARD_CAVEATS)
        if proposed_sc in _STORAGE_CLASS_CAVEATS:
            caveats.insert(0, _STORAGE_CLASS_CAVEATS[proposed_sc])
        if validation_status == "NEEDS_REVIEW" and advisor_block.get("validation_error"):
            caveats.insert(
                0,
                f"Bedrock output validation failed ({advisor_block['validation_error']}); manual review mandatory.",
            )

        rec_entry: dict[str, Any] = {
            "id": f"REC-{idx:04d}",
            "type": rec_type,
            "prefix": prefix,
            "current_storage_class": (
                str(grp["current_storage_class"]) if grp.get("current_storage_class") else "STANDARD"
            ),
            "proposed_storage_class": str(proposed_sc) if proposed_sc else None,
            "age_days": _safe_age_days(grp.get("oldest_last_modified"), now),
            "access_requests": (
                int(grp["access_requests"]) if grp.get("access_requests") is not None else None
            ),
            "minimum_object_size_bytes": int(grp.get("min_size", MIN_TRANSITION_SIZE_BYTES)),
            "confidence": default_confidence,
            "risk": str(rec.get("risk") or "MEDIUM"),
            "requires_approval": bool(rec.get("requires_approval", True)),
            "reason": str(rec.get("reason") or "Requires operator review."),
            "evidence_refs": refs,
            "caveats": caveats,
            "proposed_rule": rec.get("proposed_rule"),
        }
        formatted_recs.append(rec_entry)

    lifecycle_merge = dict(
        event.get("lifecycle_merge")
        if "lifecycle_merge" in event
        else rule_eval.get(
            "lifecycle_merge",
            {
                "existing_config": {"Rules": list(event.get("lifecycle_rules") or [])},
                "proposed_config": {"Rules": list(event.get("lifecycle_rules") or [])},
                "conflicts": [],
                "diff": "",
            },
        )
    )

    source_block: dict[str, Any] = {
        "bucket": bucket,
        "inventory_generated_at": str(inventory_generated_at) if inventory_generated_at else None,
        "inventory_age_hours": inventory_age_hours,
        "freshness_status": "FRESH" if freshness_status == "FRESH" else "STALE",
        "access_evidence": access_evidence_source,
        "lifecycle_source": (
            str(event["lifecycle_source"]) if event.get("lifecycle_source") else None
        ),
    }

    report: dict[str, Any] = {
        "report_id": f"RPT-{scan_id}",
        "scan_id": scan_id,
        "generated_at": generated_at,
        "decision": decision,
        "rule_engine_decision": rule_engine_decision,
        "validation_status": validation_status,
        "requires_human_approval": True,
        "markdown_report_key": markdown_report_key,
        "source": source_block,
        "summary": {
            "object_count": total_objects,
            "total_bytes": total_bytes,
            "candidate_groups": len(object_groups),
            "recommendation_count": len(formatted_recs),
            "conflict_count": len(lifecycle_merge.get("conflicts", [])),
        },
        "advisor": advisor_block,
        "recommendations": formatted_recs,
        "lifecycle_merge": lifecycle_merge,
    }

    validate_against_schema(report, "recommendation.json")
    return report


def render_markdown_report(report: dict[str, Any]) -> str:
    """Render a structured human-readable Markdown report alongside recommendation.json."""
    src = report["source"]
    summary = report["summary"]
    advisor = report["advisor"]
    advisor_out = advisor.get("output") or {}

    lines = [
        f"# S3 Data Lifecycle Advisor Report — `{report['scan_id']}`",
        "",
        f"- **Report ID:** `{report['report_id']}`",
        f"- **Generated At:** `{report['generated_at']}`",
        f"- **Source Bucket:** `{src['bucket']}`",
        f"- **Final Policy Gate Decision:** **`{report['decision']}`** (Rule Engine: `{report['rule_engine_decision']}`)",
        f"- **Inventory Freshness:** `{src['freshness_status']}` (age: `{src['inventory_age_hours']}` hours)",
        f"- **Access Evidence Source:** `{src['access_evidence']}`",
        "- **Human Approval Required:** **`YES (Read-Only Advisor — Zero Auto-Apply)`**",
        "",
        "## 1. Bucket & Scan Summary",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| Total Objects Analyzed | `{summary['object_count']}` |",
        f"| Total Size (Bytes) | `{summary['total_bytes']}` |",
        f"| Evaluated Prefix Groups | `{summary['candidate_groups']}` |",
        f"| Recommendations / Findings | `{summary['recommendation_count']}` |",
        f"| Lifecycle Conflicts Detected | `{summary['conflict_count']}` |",
        "",
        "## 2. Amazon Bedrock Advisor Analysis",
        "",
        f"- **Model ID:** `{advisor['model_id']}`",
        f"- **Validation Status:** `{advisor['status']}`",
    ]

    if advisor.get("validation_error"):
        lines.extend(
            [
                f"- **Validation Error:** `{advisor['validation_error']}`",
                "",
                "> **Safety Fallback Triggered:** Bedrock output failed strict schema validation. "
                "The Policy Gate blocked automatic recommendation promotion and marked this scan `NEEDS_REVIEW`.",
            ]
        )
    elif advisor_out:
        lines.extend(
            [
                f"- **Confidence:** `{advisor_out.get('confidence')}`",
                f"- **Recommended Storage Class:** `{advisor_out.get('recommended_storage_class')}`",
                "",
                f"**Explanation:** {advisor_out.get('explanation', '')}",
                "",
            ]
        )
        if advisor_out.get("risks"):
            lines.append("**Identified Risks & Caveats:**")
            for risk in advisor_out["risks"]:
                lines.append(f"- {risk}")
            lines.append("")
        if advisor_out.get("missing_evidence"):
            lines.append("**Missing Evidence:**")
            for item in advisor_out["missing_evidence"]:
                lines.append(f"- {item}")
            lines.append("")

    lines.extend(["", "## 3. Deterministic Findings & Candidate Rules", ""])
    for rec in report["recommendations"]:
        lines.extend(
            [
                f"### `{rec['id']}` — `{rec['type']}` (Prefix: `{rec['prefix'] or '(bucket-level)'}`)",
                f"- **Risk:** `{rec['risk']}` | **Requires Approval:** `{rec['requires_approval']}`",
                f"- **Storage Class:** `{rec['current_storage_class']}` -> `{rec['proposed_storage_class']}`",
                f"- **Age (days):** `{rec['age_days']}` | **Access Requests (SCA):** `{rec['access_requests']}` | **Min Object Size (bytes):** `{rec['minimum_object_size_bytes']}`",
                f"- **Reason:** {rec['reason']}",
                f"- **Evidence Refs:** `{', '.join(rec['evidence_refs'])}`",
                "",
            ]
        )

    diff_text = report["lifecycle_merge"].get("diff", "")
    lines.extend(["## 4. Safe Lifecycle Merge Unified Diff", ""])
    if diff_text:
        lines.extend(["```diff", diff_text, "```"])
    else:
        lines.append("_No non-conflicting candidate rules proposed for merge._")

    return "\n".join(lines) + "\n"


def render_sns_notification(
    report: dict[str, Any],
    *,
    report_bucket: str,
    report_key: str,
) -> tuple[str, str]:
    """Build (subject, message) for Amazon SNS email notification to the human operator."""
    src = report["source"]
    summary = report["summary"]
    decision = report["decision"]
    scan_id = report["scan_id"]

    primary = report["recommendations"][0] if report["recommendations"] else None
    if primary:
        finding_line = (
            f"{primary['type']} on prefix '{primary['prefix'] or '(bucket)'}' — {primary['reason']}"
        )
        highest_risk = max(
            (r["risk"] for r in report["recommendations"]),
            key=lambda level: {"LOW": 1, "MEDIUM": 2, "HIGH": 3}.get(level, 2),
        )
        access_info = (
            f"{primary['access_requests']} requests in analysis window"
            if primary["access_requests"] is not None
            else f"N/A ({src['access_evidence']})"
        )
    else:
        finding_line = "No actionable lifecycle transitions detected."
        highest_risk = "LOW"
        access_info = src["access_evidence"]

    freshness_str = (
        f"{src['freshness_status']} ({src['inventory_age_hours']} hours)"
        if src["inventory_age_hours"] is not None
        else src["freshness_status"]
    )
    gib = round(summary["total_bytes"] / (1024**3), 4)
    report_uri = f"s3://{report_bucket}/{report_key}"

    advisor_out = (report.get("advisor") or {}).get("output") or {}
    explanation = advisor_out.get("explanation") or (
        report.get("advisor", {}).get("validation_error")
        or "Deterministic Rule Engine evaluation completed."
    )

    subject = f"[S3 Lifecycle Advisor] {decision} | {src['bucket']} ({scan_id})"[:99]
    message_lines = [
        "S3 Data Lifecycle Advisor Recommendation Notification",
        "=====================================================",
        f"Scan ID:            {scan_id}",
        f"Bucket:             {src['bucket']}",
        f"Decision:           {decision} (Rule Engine: {report['rule_engine_decision']})",
        f"Finding:            {finding_line}",
        f"Evidence freshness: {freshness_str}",
        f"Object group:       {gib} GiB ({summary['total_bytes']} bytes) / {summary['object_count']} objects",
        f"Access evidence:    {access_info}",
        f"Risk:               {highest_risk}",
        "Approval:           REQUIRED (Human-in-the-loop; zero automatic S3 mutations)",
        f"Report (JSON):      {report_uri}",
        f"Report (Markdown):  s3://{report_bucket}/{report.get('markdown_report_key') or ''}",
        "",
        "Advisor Summary:",
        str(explanation),
    ]
    return subject, "\n".join(message_lines)
