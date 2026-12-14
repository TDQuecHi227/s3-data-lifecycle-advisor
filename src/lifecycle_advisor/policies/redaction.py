"""Redaction helpers to sanitize untrusted S3 metadata before sending to Bedrock."""

import copy
import re
from typing import Any

_SENSITIVE_PATTERNS = (
    re.compile(r"(AKIA|ASIA)[0-9A-Z]{16}"),
    re.compile(r"(?i)(secret|password|token|api[_-]?key)\s*[:=]\s*\S+"),
    re.compile(r"(?i)instruction\s*[:=]\s*.*"),
)

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def redact_text(value: str, max_length: int = 256) -> str:
    """Strip control chars, mask credential-like patterns, and bound length."""
    cleaned = _CONTROL_CHARS.sub("", value).strip()
    for pattern in _SENSITIVE_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    if len(cleaned) > max_length:
        return cleaned[: max_length - 3] + "..."
    return cleaned


def redact_evidence_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Return a sanitized deep copy of an evidence bundle for downstream AI explanation."""
    sanitized = copy.deepcopy(bundle)
    for group in sanitized.get("object_groups", []):
        if isinstance(group.get("prefix"), str):
            group["prefix"] = redact_text(group["prefix"], max_length=256)
    return sanitized
