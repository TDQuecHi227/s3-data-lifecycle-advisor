"""Amazon Bedrock Runtime adapter (Converse API, anti-prompt-injection separation, retry & redaction)."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from lifecycle_advisor.config import (
    DEFAULT_BEDROCK_MAX_RETRIES,
    DEFAULT_BEDROCK_MAX_TOKENS,
    DEFAULT_BEDROCK_MODEL_ID,
    DEFAULT_BEDROCK_TIMEOUT_SECONDS,
    DEFAULT_REGION,
)
from lifecycle_advisor.policies.redaction import redact_evidence_bundle, redact_text

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

_PROMPT_PATH = Path(__file__).resolve().parents[1] / "prompts" / "advisor.txt"

_RETRYABLE_ERROR_CODES = frozenset(
    {
        "ThrottlingException",
        "ServiceUnavailableException",
        "InternalServerException",
        "ModelTimeoutException",
        "TooManyRequestsException",
    }
)


class BedrockAdvisorError(RuntimeError):
    """Raised when Amazon Bedrock Converse invocation fails permanently."""


class BedrockThrottlingError(BedrockAdvisorError):
    """Raised when Bedrock throttling or transient timeout persists after retries."""


@dataclass(frozen=True)
class BedrockAdvisorResponse:
    model_id: str
    raw_text: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    stop_reason: str


def _sanitize_value(value: Any) -> Any:
    """Recursively sanitize untrusted strings before embedding in prompt blocks."""
    if isinstance(value, str):
        # Prevent closing XML delimiter breakout from untrusted metadata
        escaped = value.replace("</untrusted_evidence>", "[REDACTED_TAG]").replace(
            "</candidate_evaluation>", "[REDACTED_TAG]"
        )
        return redact_text(escaped, max_length=512)
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, dict):
        return {redact_text(str(k), max_length=128): _sanitize_value(v) for k, v in value.items()}
    return value


def load_prompt_sections(prompt_path: Path | None = None) -> tuple[str, str]:
    """Load advisor.txt and split into (system_prompt, user_template)."""
    path = prompt_path or _PROMPT_PATH
    raw = path.read_text(encoding="utf-8")
    if "[SYSTEM]" in raw and "[USER]" in raw:
        after_sys = raw.split("[SYSTEM]", 1)[1]
        sys_part, user_part = after_sys.split("[USER]", 1)
        return sys_part.strip(), user_part.strip()
    return "You provide cautious, evidence-grounded S3 lifecycle analysis.", raw.strip()


def build_advisor_prompts(
    evidence_bundle: dict[str, Any],
    candidate_evaluation: dict[str, Any],
    *,
    prompt_path: Path | None = None,
) -> tuple[str, str]:
    """Render separated system prompt and untrusted user message without leaking raw secrets."""
    system_prompt, user_template = load_prompt_sections(prompt_path)
    safe_evidence = _sanitize_value(redact_evidence_bundle(evidence_bundle))
    safe_candidate = _sanitize_value(candidate_evaluation)

    evidence_json = json.dumps(safe_evidence, ensure_ascii=False, sort_keys=True)
    candidate_json = json.dumps(safe_candidate, ensure_ascii=False, sort_keys=True)

    user_prompt = user_template.replace("{{evidence_json}}", evidence_json).replace(
        "{{candidate_json}}", candidate_json
    )
    return system_prompt, user_prompt


class BedrockAdapter:
    """Read-only Amazon Bedrock Runtime wrapper using Converse API with temperature=0.0."""

    def __init__(
        self,
        client: Any | None = None,
        *,
        region_name: str = DEFAULT_REGION,
        model_id: str = DEFAULT_BEDROCK_MODEL_ID,
        max_tokens: int = DEFAULT_BEDROCK_MAX_TOKENS,
        timeout_seconds: int = DEFAULT_BEDROCK_TIMEOUT_SECONDS,
        max_retries: int = DEFAULT_BEDROCK_MAX_RETRIES,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if client is not None:
            self._client = client
        else:
            boto_cfg = Config(
                connect_timeout=10,
                read_timeout=timeout_seconds,
                retries={"max_attempts": 1, "mode": "standard"},
            )
            self._client = boto3.client(
                "bedrock-runtime",
                region_name=region_name,
                config=boto_cfg,
            )
        self._model_id = model_id
        self._max_tokens = max_tokens
        self._max_retries = max(1, max_retries)
        self._sleep_fn = sleep_fn

    @property
    def model_id(self) -> str:
        return self._model_id

    def invoke_advisor(
        self,
        evidence_bundle: dict[str, Any],
        candidate_evaluation: dict[str, Any],
        *,
        scan_id: str = "unknown",
    ) -> BedrockAdvisorResponse:
        """Call bedrock-runtime converse() with exponential backoff and redacted structured logging."""
        system_prompt, user_prompt = build_advisor_prompts(evidence_bundle, candidate_evaluation)

        last_exc: Exception | None = None
        for attempt in range(1, self._max_retries + 1):
            started = time.monotonic()
            try:
                response = self._client.converse(
                    modelId=self._model_id,
                    system=[{"text": system_prompt}],
                    messages=[
                        {
                            "role": "user",
                            "content": [{"text": user_prompt}],
                        }
                    ],
                    inferenceConfig={
                        "maxTokens": self._max_tokens,
                        "temperature": 0.0,
                    },
                )
                latency_ms = int((time.monotonic() - started) * 1000)
                content_blocks = (
                    response.get("output", {}).get("message", {}).get("content", [])
                )
                text_parts = [
                    block["text"]
                    for block in content_blocks
                    if isinstance(block, dict) and isinstance(block.get("text"), str)
                ]
                raw_text = "\n".join(text_parts).strip()
                usage = response.get("usage") or {}
                input_tokens = int(usage.get("inputTokens", 0))
                output_tokens = int(usage.get("outputTokens", 0))
                stop_reason = str(response.get("stopReason", "end_turn"))

                # Redacted operational log: never log raw prompt or object metadata
                logger.info(
                    json.dumps(
                        {
                            "event": "bedrock_converse_succeeded",
                            "scan_id": redact_text(str(scan_id), max_length=128),
                            "model_id": self._model_id,
                            "attempt": attempt,
                            "latency_ms": latency_ms,
                            "input_tokens": input_tokens,
                            "output_tokens": output_tokens,
                            "stop_reason": stop_reason,
                        }
                    )
                )
                return BedrockAdvisorResponse(
                    model_id=self._model_id,
                    raw_text=raw_text,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    stop_reason=stop_reason,
                )
            except ClientError as exc:
                last_exc = exc
                err_info = exc.response.get("Error", {})
                code = err_info.get("Code", "UnknownError")
                msg = redact_text(str(err_info.get("Message", "")), max_length=256)
                is_retryable = code in _RETRYABLE_ERROR_CODES
                logger.warning(
                    json.dumps(
                        {
                            "event": "bedrock_converse_error",
                            "scan_id": redact_text(str(scan_id), max_length=128),
                            "model_id": self._model_id,
                            "attempt": attempt,
                            "max_retries": self._max_retries,
                            "error_code": code,
                            "error_message": msg,
                            "retryable": is_retryable,
                        }
                    )
                )
                if is_retryable and attempt < self._max_retries:
                    self._sleep_fn(float(2 ** (attempt - 1)))
                    continue
                if is_retryable:
                    raise BedrockThrottlingError(
                        f"Bedrock throttled/unavailable after {attempt} attempts ({code})."
                    ) from exc
                raise BedrockAdvisorError(
                    f"Bedrock Converse invocation failed ({code}): {msg}"
                ) from exc
            except (BotoCoreError, TimeoutError) as exc:
                last_exc = exc
                logger.warning(
                    json.dumps(
                        {
                            "event": "bedrock_converse_transport_error",
                            "scan_id": redact_text(str(scan_id), max_length=128),
                            "model_id": self._model_id,
                            "attempt": attempt,
                            "error_type": type(exc).__name__,
                        }
                    )
                )
                if attempt < self._max_retries:
                    self._sleep_fn(float(2 ** (attempt - 1)))
                    continue
                raise BedrockThrottlingError(
                    f"Bedrock transport/timeout failure after {attempt} attempts."
                ) from exc

        raise BedrockAdvisorError("Bedrock invocation exhausted retries.") from last_exc
