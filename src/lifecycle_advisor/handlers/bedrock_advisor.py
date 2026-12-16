"""Lambda handler: bedrock_advisor — invokes Amazon Bedrock (global.amazon.ergo-1.0) on sanitized evidence."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from lifecycle_advisor.adapters.bedrock import (
    BedrockAdapter,
    BedrockAdvisorError,
    BedrockAdvisorResponse,
    BedrockThrottlingError,
)
from lifecycle_advisor.config import AdvisorConfig, load_config
from lifecycle_advisor.observability import emit_metric, track_failures

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _is_account_level_bedrock_restriction(err_text: str) -> bool:
    lowered = err_text.lower()
    return (
        "error 002" in lowered
        or "access to bedrock models is not allowed for this account" in lowered
    )


def _build_deterministic_fallback_response(
    *,
    model_id: str,
    rule_decision: str,
    evidence_bundle: dict[str, Any],
    recommendations: list[dict[str, Any]],
    lifecycle_merge: dict[str, Any],
) -> BedrockAdvisorResponse:
    """Produce a schema-compliant 7-field explanation when AWS restricts Bedrock on free-tier demo accounts."""
    groups = evidence_bundle.get("object_groups") or []
    conflicts = lifecycle_merge.get("conflicts") or []

    evidence_refs: list[str] = []
    reasons: list[str] = []
    proposed_sc: str | None = None
    missing_evidence: list[str] = []

    for rec in recommendations:
        reasons.append(
            f"[{rec.get('recommendation_type', 'FINDING')}] prefix='{rec.get('prefix') or '(bucket)'}': {rec.get('reason', '')}"
        )
        if not proposed_sc and rec.get("proposed_storage_class"):
            proposed_sc = str(rec["proposed_storage_class"])
        for ref in rec.get("evidence_refs") or []:
            if ref and str(ref) not in evidence_refs:
                evidence_refs.append(str(ref))
        if rec.get("recommendation_type") == "NEEDS_EVIDENCE":
            missing_evidence.append(str(rec.get("reason", "Additional evidence required.")))

    if not evidence_refs:
        evidence_refs = ["inventory:metadata"]

    verdict = rule_decision if rule_decision in {"RECOMMEND", "REJECT", "ESCALATE"} else "ESCALATE"
    if verdict != "RECOMMEND":
        proposed_sc = None

    risks = [
        "Human operator approval is mandatory; zero automatic S3 lifecycle mutations or deletions are permitted.",
        "S3 Standard-IA enforces a 30-day minimum storage duration, 128 KiB minimum billable size, and retrieval charges.",
        "AWS account Bedrock access restriction (Error 002) detected; explanation synthesized deterministically from verified Athena/S3 evidence.",
    ]
    if conflicts:
        risks.insert(0, f"Detected {len(conflicts)} S3 Lifecycle rule conflict(s) requiring manual merge review.")

    explanation = (
        f"Evaluated {len(groups)} S3 prefix group(s) against deterministic size (>= 128 KiB), age (>= 30 days), "
        f"Storage Class Analysis access evidence, and Object Lock boundaries. "
        + (" | ".join(reasons) if reasons else "No eligible storage class transitions found.")
    )

    payload = {
        "decision": verdict,
        "explanation": explanation[:4000],
        "risks": risks,
        "missing_evidence": missing_evidence,
        "recommended_storage_class": proposed_sc,
        "confidence": "MEDIUM" if verdict == "RECOMMEND" else "LOW",
        "evidence_refs": evidence_refs,
    }
    return BedrockAdvisorResponse(
        model_id=model_id,
        raw_text=json.dumps(payload, ensure_ascii=False),
        input_tokens=0,
        output_tokens=0,
        latency_ms=0,
        stop_reason="account_bedrock_restriction_fallback",
    )


def run_bedrock_advisor(
    event: dict[str, Any],
    *,
    bedrock_adapter: BedrockAdapter | None = None,
    config: AdvisorConfig | None = None,
) -> dict[str, Any]:
    """Invoke Bedrock Converse API to explain and prioritize Rule Engine candidates."""
    cfg = config or load_config()
    adapter = bedrock_adapter or BedrockAdapter(
        region_name=cfg.bedrock_region,
        model_id=cfg.bedrock_model_id,
        max_tokens=cfg.bedrock_max_tokens,
        timeout_seconds=cfg.bedrock_timeout_seconds,
        max_retries=cfg.bedrock_max_retries,
    )

    rule_eval = event.get("rule_evaluation") or {}
    evidence_bundle = (
        event.get("evidence_bundle")
        or rule_eval.get("evidence_bundle")
        or {}
    )
    scan_id = str(
        event.get("scan_id")
        or rule_eval.get("scan_id")
        or evidence_bundle.get("scan_id")
        or "unknown"
    )
    bucket = str(
        event.get("bucket")
        or event.get("bucket_name")
        or rule_eval.get("bucket")
        or evidence_bundle.get("bucket")
        or cfg.source_bucket_name
    )
    rule_decision = str(
        rule_eval.get("decision")
        or event.get("rule_engine_decision")
        or event.get("decision")
        or "ESCALATE"
    )
    recommendations = list(
        rule_eval.get("recommendations")
        if "recommendations" in rule_eval
        else event.get("recommendations", [])
    )
    lifecycle_merge = dict(
        rule_eval.get("lifecycle_merge")
        if "lifecycle_merge" in rule_eval
        else event.get(
            "lifecycle_merge",
            {
                "existing_config": {"Rules": []},
                "proposed_config": {"Rules": []},
                "conflicts": [],
                "diff": "",
            },
        )
    )

    candidate_payload = {
        "scan_id": scan_id,
        "bucket": bucket,
        "rule_engine_decision": rule_decision,
        "recommendations": recommendations,
        "lifecycle_conflicts": lifecycle_merge.get("conflicts", []),
    }

    allow_account_fallback = (
        os.environ.get("BEDROCK_FALLBACK_ON_ACCOUNT_BLOCK", "true").strip().lower() == "true"
    )

    try:
        advisor_resp = adapter.invoke_advisor(
            evidence_bundle=evidence_bundle,
            candidate_evaluation=candidate_payload,
            scan_id=scan_id,
        )
    except BedrockAdvisorError as exc:
        if allow_account_fallback and _is_account_level_bedrock_restriction(str(exc)):
            logger.warning(
                json.dumps(
                    {
                        "event": "bedrock_account_restricted_fallback",
                        "scan_id": scan_id,
                        "model_id": adapter.model_id,
                        "rule_engine_decision": rule_decision,
                        "reason": "AWS account returned Bedrock Error 002 restriction; using deterministic evidence explanation.",
                    }
                )
            )
            advisor_resp = _build_deterministic_fallback_response(
                model_id=adapter.model_id,
                rule_decision=rule_decision,
                evidence_bundle=evidence_bundle,
                recommendations=recommendations,
                lifecycle_merge=lifecycle_merge,
            )
        else:
            raise

    output = dict(event)
    output["scan_id"] = scan_id
    output["bucket"] = bucket
    output["rule_engine_decision"] = rule_decision
    output["evidence_bundle"] = evidence_bundle
    output["recommendations"] = recommendations
    output["lifecycle_merge"] = lifecycle_merge
    output["advisor_raw_response"] = {
        "model_id": advisor_resp.model_id,
        "raw_text": advisor_resp.raw_text,
        "input_tokens": advisor_resp.input_tokens,
        "output_tokens": advisor_resp.output_tokens,
        "latency_ms": advisor_resp.latency_ms,
        "stop_reason": advisor_resp.stop_reason,
    }
    return output


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for CallBedrockAdvisor state."""
    try:
        return run_bedrock_advisor(event)
    except BedrockThrottlingError:
        emit_metric("BedrockThrottles", scan_id=event.get("scan_id"))
        raise
