"""Stale inventory, Athena timeout, Bedrock throttling, malformed Bedrock JSON."""
from datetime import datetime, timedelta, timezone

import pytest

from conftest import FakeBedrock, make_group, make_upstream, run_pipeline
from lifecycle_advisor.adapters.bedrock import BedrockThrottlingError
from lifecycle_advisor.handlers.check_freshness import evaluate_freshness
from lifecycle_advisor.handlers.bedrock_advisor import run_bedrock_advisor

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def _stamp(hours: float) -> str:
    return (NOW - timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


def test_inventory_older_than_48h_is_stale():
    out = evaluate_freshness({"inventory_timestamp": _stamp(49)}, now_utc=NOW)
    assert out["freshness_status"] == "STALE"


def test_inventory_within_48h_is_fresh():
    out = evaluate_freshness({"inventory_timestamp": _stamp(47)}, now_utc=NOW)
    assert out["freshness_status"] == "FRESH"


def test_bedrock_throttling_propagates_for_step_functions_retry():
    bedrock = FakeBedrock(error=BedrockThrottlingError("ThrottlingException"))
    with pytest.raises(BedrockThrottlingError):
        run_bedrock_advisor({"scan_id": "S", "bucket": "b", "rule_evaluation": {"decision": "RECOMMEND"}},
                            bedrock_adapter=bedrock)


def test_malformed_bedrock_json_yields_needs_review_and_report(fake_s3):
    out = run_pipeline(make_upstream([make_group()]), FakeBedrock("this is not json"), fake_s3)
    assert out["decision"] == "NEEDS_REVIEW"
    assert out["validation_status"] == "NEEDS_REVIEW"
    assert fake_s3.mutation_calls() == []


class _FakeAthena:
    def __init__(self, state):
        self.state = state
        self.stopped = False

    def start_query_execution(self, **kw):
        return {"QueryExecutionId": "q-1"}

    def get_query_execution(self, QueryExecutionId):
        return {"QueryExecution": {"Status": {"State": self.state, "StateChangeReason": "boom"}}}

    def stop_query_execution(self, QueryExecutionId):
        self.stopped = True


def _adapter(client):
    from lifecycle_advisor.adapters.athena import AthenaAdapter
    clock = iter(range(0, 1000, 10))  # each poll advances 10 virtual seconds
    return AthenaAdapter(client=client, sleep_fn=lambda s: None, monotonic_fn=lambda: next(clock))


def test_athena_timeout_stops_query_and_raises():
    from lifecycle_advisor.adapters.athena import AthenaQueryTimeoutError
    client = _FakeAthena("RUNNING")
    with pytest.raises(AthenaQueryTimeoutError):
        _adapter(client).run_query("SELECT a FROM t", database="d", workgroup="w", timeout_seconds=30)
    assert client.stopped


def test_athena_failed_state_raises_query_error():
    from lifecycle_advisor.adapters.athena import AthenaQueryError
    with pytest.raises(AthenaQueryError):
        _adapter(_FakeAthena("FAILED")).run_query("SELECT a FROM t", database="d", workgroup="w")
