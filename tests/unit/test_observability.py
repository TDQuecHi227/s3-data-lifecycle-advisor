import json

import pytest

from lifecycle_advisor.observability import METRIC_NAMES, NAMESPACE, emit_metric, track_failures


def _emf(capsys):
    return [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]


def test_emf_record_shape(capsys):
    emit_metric("ScansStarted", scan_id="S1")
    rec = _emf(capsys)[0]
    spec = rec["_aws"]["CloudWatchMetrics"][0]
    assert spec["Namespace"] == NAMESPACE
    assert spec["Metrics"] == [{"Name": "ScansStarted", "Unit": "Count"}]
    assert rec["ScansStarted"] == 1 and rec["scan_id"] == "S1"


def test_unknown_metric_rejected():
    with pytest.raises(ValueError):
        emit_metric("Nope")


def test_disabled_via_env(capsys, monkeypatch):
    monkeypatch.setenv("METRICS_ENABLED", "false")
    emit_metric("ScansStarted")
    assert capsys.readouterr().out == ""


def test_track_failures_emits_and_reraises(capsys):
    @track_failures
    def boom(event, context=None):
        raise RuntimeError("x")

    with pytest.raises(RuntimeError):
        boom({"scan_id": "S9"})
    rec = _emf(capsys)[0]
    assert rec["ScansFailed"] == 1 and rec["error"] == "RuntimeError"


def test_all_ten_required_metrics_defined():
    assert len(METRIC_NAMES) == 10
