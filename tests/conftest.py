"""Shared fixtures/fakes for integration, security and failure tests."""
from __future__ import annotations

import json
from typing import Any

import pytest

from lifecycle_advisor.adapters.bedrock import BedrockAdvisorResponse

BUCKET = "storagestack-sourcebucketddd2130a-jwlvtkenmno2"

MUTATION_PREFIXES = ("put_bucket_lifecycle", "delete_", "put_object_retention", "put_object_legal_hold")


def make_group(**overrides: Any) -> dict[str, Any]:
    group = {
        "prefix": "reports/old/",
        "object_count": 1200,
        "total_bytes": 500_000_000,
        "min_size": 262_144,
        "current_storage_class": "STANDARD",
        "oldest_last_modified": "2026-06-01T00:00:00Z",
        "access_requests": 4,
        "retrieved_bytes": 2_048_000,
        "has_object_lock": False,
        "has_legal_hold": False,
    }
    group.update(overrides)
    return group


def make_upstream(groups: list[dict[str, Any]], rules: list[dict[str, Any]] | None = None, **extra: Any) -> dict[str, Any]:
    event = {
        "scan_id": "SCAN-QA-01",
        "bucket": BUCKET,
        "inventory_generated_at": "2026-12-14T00:00:00Z",
        "freshness": {"status": "FRESH", "age_hours": 6.0, "max_allowed_hours": 48},
        "versioning_enabled": False,
        "noncurrent_version_count": 0,
        "multipart_uploads_pending": 0,
        "lifecycle_rules": rules if rules is not None else [
            {"ID": "abort-multipart", "Status": "Enabled", "Filter": {},
             "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 7}}
        ],
        "athena_results": groups,
    }
    event.update(extra)
    return event


class FakeBedrock:
    """Stands in for BedrockAdapter; returns canned text or raises."""

    model_id = "fake-model"

    def __init__(self, raw_text: str | None = None, error: Exception | None = None) -> None:
        self.raw_text = raw_text
        self.error = error
        self.calls = 0

    def invoke_advisor(self, *, evidence_bundle, candidate_evaluation, scan_id):
        self.calls += 1
        if self.error:
            raise self.error
        return BedrockAdvisorResponse(
            model_id=self.model_id, raw_text=self.raw_text or "", input_tokens=10,
            output_tokens=10, latency_ms=1, stop_reason="end_turn",
        )


def advisor_json(decision: str = "RECOMMEND", storage_class: str | None = "STANDARD_IA") -> str:
    return json.dumps({
        "decision": decision,
        "explanation": "Grounded in evidence.",
        "risks": ["Minimum storage duration of 30 days applies."],
        "missing_evidence": [],
        "recommended_storage_class": storage_class,
        "confidence": "HIGH",
        "evidence_refs": ["object_groups[0]"],
    })


class RecordingS3:
    """Fake S3 client that records every call; any mutation API is flagged."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.puts: list[dict[str, Any]] = []

    def put_object(self, **kwargs):
        self.calls.append("put_object")
        self.puts.append(kwargs)
        return {}

    def __getattr__(self, name: str):
        def _record(*a, **k):
            self.calls.append(name)
            return {}
        return _record

    def mutation_calls(self) -> list[str]:
        return [c for c in self.calls if c.startswith(MUTATION_PREFIXES)]


@pytest.fixture
def fake_s3() -> RecordingS3:
    return RecordingS3()


def run_pipeline(upstream: dict[str, Any], bedrock: FakeBedrock, s3: RecordingS3) -> dict[str, Any]:
    """normalize -> evaluate -> advisor (fake Bedrock) -> validate -> report (fake S3)."""
    from lifecycle_advisor.config import load_config
    from lifecycle_advisor.handlers.bedrock_advisor import run_bedrock_advisor
    from lifecycle_advisor.handlers.evaluate_rules import handler as evaluate
    from lifecycle_advisor.handlers.generate_report import persist_scan_report
    from lifecycle_advisor.handlers.normalize_evidence import handler as normalize
    from lifecycle_advisor.handlers.validate_advisor_output import validate_advisor_event

    bundle = normalize(upstream)
    evaluated = evaluate({"evidence_bundle": bundle})
    advised = run_bedrock_advisor(
        {"scan_id": evaluated["scan_id"], "bucket": evaluated["bucket"], "rule_evaluation": evaluated},
        bedrock_adapter=bedrock,
        config=load_config(),
    )
    validated = validate_advisor_event(advised)
    return persist_scan_report(validated, s3_client=s3, config=load_config())
