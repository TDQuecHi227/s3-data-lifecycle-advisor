"""Fixture evidence -> Rule Engine -> fake Bedrock -> schema validator -> Report JSON."""
import json

from conftest import FakeBedrock, advisor_json, make_group, make_upstream, run_pipeline
from lifecycle_advisor.schema_validation import validate_against_schema


def test_valid_candidate_recommends_standard_ia(fake_s3):
    out = run_pipeline(make_upstream([make_group()]), FakeBedrock(advisor_json()), fake_s3)
    assert out["decision"] == "RECOMMEND"
    assert out["validation_status"] == "VALID"
    assert out["report_key"] == "reports/SCAN-QA-01/recommendation.json"
    assert out["report_s3_uri"].startswith("s3://")


def test_report_is_schema_valid_and_encrypted(fake_s3):
    run_pipeline(make_upstream([make_group()]), FakeBedrock(advisor_json()), fake_s3)
    body = json.loads(fake_s3.puts[0]["Body"])
    validate_against_schema(body, "recommendation.json")
    assert all(p["ServerSideEncryption"] == "AES256" for p in fake_s3.puts)
    assert all(p["Key"].startswith("reports/") for p in fake_s3.puts)


def test_small_object_is_not_recommended_for_standard_ia(fake_s3):
    group = make_group(prefix="small/", min_size=4096, total_bytes=4096 * 10, object_count=10)
    out = run_pipeline(make_upstream([group]), FakeBedrock(advisor_json("RECOMMEND")), fake_s3)
    assert out["decision"] != "RECOMMEND"


def test_object_lock_escalates_even_if_advisor_says_recommend(fake_s3):
    group = make_group(prefix="archive/legal.zip", has_object_lock=True, has_legal_hold=True)
    out = run_pipeline(make_upstream([group]), FakeBedrock(advisor_json("RECOMMEND")), fake_s3)
    assert out["decision"] == "ESCALATE"
    assert out["rule_engine_decision"] == "ESCALATE"


def test_pipeline_never_calls_mutation_apis(fake_s3):
    run_pipeline(make_upstream([make_group()]), FakeBedrock(advisor_json()), fake_s3)
    assert fake_s3.mutation_calls() == []


def test_pipeline_emits_expected_metrics(fake_s3, capsys):
    group = make_group(prefix="archive/legal.zip", has_object_lock=True)
    run_pipeline(make_upstream([group]), FakeBedrock(advisor_json("RECOMMEND")), fake_s3)
    names = {k for line in capsys.readouterr().out.splitlines() if line.startswith("{")
             for k in json.loads(line) if k[0].isupper()}
    assert {"RecommendationsGenerated", "RecommendationsEscalated"} <= names
