"""Lambda handler: validate_advisor_output — enforces schemas/advisor-output.json & deterministic Policy Gate."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from lifecycle_advisor.config import DEFAULT_BEDROCK_MODEL_ID
from lifecycle_advisor.observability import emit_metric, track_failures
from lifecycle_advisor.policies.redaction import redact_text
from lifecycle_advisor.schema_validation import SchemaValidationError, validate_against_schema

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_FENCE_PATTERN = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


def _strip_markdown_fences(raw_text: str) -> str:
    text = raw_text.strip()
    match = _FENCE_PATTERN.match(text)
    if match:
        return match.group(1).strip()
    return text


def parse_and_validate_advisor_json(raw_text: str) -> dict[str, Any]:
    """Parse raw LLM output and validate strictly against schemas/advisor-output.json."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise SchemaValidationError("Advisor response text is empty.")

    cleaned = _strip_markdown_fences(raw_text)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise SchemaValidationError(f"Malformed JSON from Bedrock advisor: {exc.msg}") from exc

    if not isinstance(parsed, dict):
        raise SchemaValidationError("Advisor JSON root must be an object.")

    validate_against_schema(parsed, "advisor-output.json")
    return parsed


def apply_deterministic_policy_gate(
    *,
    rule_engine_decision: str,
    advisor_decision: str,
) -> tuple[str, str | None]:
    """Combine Rule Engine and AI verdict without ever allowing AI to weaken deterministic safety."""
    rule_verdict = rule_engine_decision.upper()
    ai_verdict = advisor_decision.upper()

    if rule_verdict == "ESCALATE":
        if ai_verdict != "ESCALATE":
            return (
                "ESCALATE",
                f"PolicyGate preserved Rule Engine ESCALATE over advisor '{ai_verdict}'.",
            )
        return "ESCALATE", None

    if rule_verdict == "REJECT":
        if ai_verdict == "ESCALATE":
            return "ESCALATE", None
        if ai_verdict == "RECOMMEND":
            return (
                "REJECT",
                "PolicyGate blocked advisor attempt to upgrade Rule Engine REJECT to RECOMMEND.",
            )
        return "REJECT", None

    # rule_verdict == "RECOMMEND"
    if ai_verdict in {"RECOMMEND", "ESCALATE", "REJECT"}:
        return ai_verdict, None
    return "ESCALATE", f"Unrecognized advisor verdict '{ai_verdict}'; escalated for review."


def validate_advisor_event(event: dict[str, Any]) -> dict[str, Any]:
    """Validate Bedrock output; route parse/schema errors safely to NEEDS_REVIEW (never RECOMMEND)."""
    rule_eval = event.get("rule_evaluation") or {}
    rule_decision = str(
        event.get("rule_engine_decision")
        or rule_eval.get("decision")
        or event.get("decision")
        or "ESCALATE"
    )
    raw_resp = event.get("advisor_raw_response") or {}
    model_id = str(raw_resp.get("model_id") or event.get("model_id") or DEFAULT_BEDROCK_MODEL_ID)
    raw_text = (
        raw_resp.get("raw_text")
        if "raw_text" in raw_resp
        else event.get("advisor_raw_text", "")
    )

    output = dict(event)
    output["rule_engine_decision"] = rule_decision

    try:
        validated_output = parse_and_validate_advisor_json(str(raw_text or ""))
    except SchemaValidationError as exc:
        err_msg = redact_text(str(exc), max_length=512)
        emit_metric("AdvisorSchemaFailures", scan_id=output.get("scan_id"))
        output["validation_status"] = "NEEDS_REVIEW"
        output["decision"] = "NEEDS_REVIEW"
        output["advisor"] = {
            "model_id": model_id,
            "status": "NEEDS_REVIEW",
            "output": None,
            "validation_error": err_msg,
        }
        logger.warning(
            json.dumps(
                {
                    "event": "advisor_schema_validation_failed",
                    "scan_id": output.get("scan_id"),
                    "bucket": output.get("bucket") or output.get("bucket_name"),
                    "rule_engine_decision": rule_decision,
                    "decision": "NEEDS_REVIEW",
                    "validation_error": err_msg,
                }
            )
        )
        return output

    final_decision, gate_override_note = apply_deterministic_policy_gate(
        rule_engine_decision=rule_decision,
        advisor_decision=validated_output["decision"],
    )

    sanitized_output = dict(validated_output)
    if gate_override_note:
        risks = list(sanitized_output.get("risks", []))
        risks.append(gate_override_note)
        sanitized_output["risks"] = risks
        if final_decision != "RECOMMEND":
            sanitized_output["recommended_storage_class"] = None

    output["validation_status"] = "VALID"
    output["decision"] = final_decision
    output["advisor"] = {
        "model_id": model_id,
        "status": "VALID",
        "output": sanitized_output,
        "validation_error": None,
    }

    logger.info(
        json.dumps(
            {
                "event": "advisor_output_validated",
                "scan_id": output.get("scan_id"),
                "bucket": output.get("bucket") or output.get("bucket_name"),
                "rule_engine_decision": rule_decision,
                "advisor_decision": validated_output["decision"],
                "final_decision": final_decision,
                "gate_override": gate_override_note is not None,
            }
        )
    )
    return output


@track_failures
def handler(event: dict[str, Any], context: Any = None) -> dict[str, Any]:
    """AWS Lambda entrypoint for ValidateAdvisorOutput state."""
    return validate_advisor_event(event)
