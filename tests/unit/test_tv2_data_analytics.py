"""Unit tests for TV2 deliverables: fixtures, SQL guards, S3/Glue/Athena adapters, 4 Lambdas, and AnalyticsStack."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from botocore.exceptions import ClientError

from lifecycle_advisor.adapters.athena import (
    AthenaAdapter,
    AthenaQueryError,
    AthenaQueryTimeoutError,
    UnsafeQueryError,
    assert_safe_query,
)
from lifecycle_advisor.adapters.glue import GlueAdapter
from lifecycle_advisor.adapters.s3 import S3Adapter
from lifecycle_advisor.config import AdvisorConfig
from lifecycle_advisor.handlers.check_freshness import evaluate_freshness
from lifecycle_advisor.handlers.read_lifecycle_config import read_bucket_lifecycle
from lifecycle_advisor.handlers.run_athena_queries import execute_analytics_queries
from lifecycle_advisor.handlers.validate_input import InputValidationError, validate_scan_input

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = REPO_ROOT / "fixtures"
SQL_DIR = REPO_ROOT / "sql"

TEST_CONFIG = AdvisorConfig(
    region="us-east-1",
    allowed_buckets=("storagestack-sourcebucketddd2130a-jwlvtkenmno2",),
    source_bucket_name="storagestack-sourcebucketddd2130a-jwlvtkenmno2",
    inventory_bucket_name="storagestack-inventorybucketa869b8cb-avjp9csg1wtb",
    query_results_bucket_name="storagestack-queryresultsbucketa33a3e24-erkccdblo22b",
    glue_database_name="s3_lifecycle_advisor",
    athena_workgroup_name="s3-lifecycle-advisor-workgroup",
    freshness_threshold_hours=48.0,
    athena_query_timeout_seconds=10,
    inventory_prefix="fixtures/inventory-parquet/",
)


# ---------------------------------------------------------------------------
# 1. Fixtures & SQL verification
# ---------------------------------------------------------------------------


def test_fixtures_cover_all_four_required_scenarios() -> None:
    csv_path = FIXTURES_DIR / "inventory.csv"
    parquet_path = FIXTURES_DIR / "inventory.parquet"
    sca_path = FIXTURES_DIR / "storage-class-analysis.csv"
    existing_lc_path = FIXTURES_DIR / "lifecycle-existing.json"
    conflict_lc_path = FIXTURES_DIR / "lifecycle-conflict.json"

    assert csv_path.exists()
    assert parquet_path.exists()
    assert sca_path.exists()
    assert existing_lc_path.exists()
    assert conflict_lc_path.exists()

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))

    parquet_table = pq.read_table(parquet_path)
    assert parquet_table.num_rows == len(csv_rows)

    # Case 1: STANDARD object >= 128 KiB older than 30 days
    assert any(
        r["storage_class"] == "STANDARD"
        and r["is_latest"] == "true"
        and r["is_delete_marker"] == "false"
        and int(r["size"]) >= 131072
        and r["key"].startswith("reports/old/")
        for r in csv_rows
    )
    # Case 2: Small object < 128 KiB
    assert any(
        r["is_latest"] == "true" and r["is_delete_marker"] == "false" and int(r["size"]) < 131072
        for r in csv_rows
    )
    # Case 3: Object Lock COMPLIANCE / Legal Hold ON
    assert any(
        r["object_lock_mode"] == "COMPLIANCE" and r["object_lock_legal_hold_status"] == "ON"
        for r in csv_rows
    )
    # Case 4: > 5 noncurrent versions for a key
    noncurrent_logs = [
        r for r in csv_rows if r["key"] == "logs/old/app.log" and r["is_latest"] == "false"
    ]
    assert len(noncurrent_logs) > 5

    # Lifecycle fixtures
    existing_lc = json.loads(existing_lc_path.read_text(encoding="utf-8"))
    assert len(existing_lc["Rules"]) == 1
    assert existing_lc["Rules"][0]["ID"] == "abort-multipart"

    conflict_lc = json.loads(conflict_lc_path.read_text(encoding="utf-8"))
    rule_ids = {rule["ID"] for rule in conflict_lc["Rules"]}
    assert "reports-to-ia-30d" in rule_ids
    assert "reports-to-glacier-10d" in rule_ids


@pytest.mark.parametrize(
    "sql_file",
    [
        "storage_by_class.sql",
        "old_objects.sql",
        "noncurrent_versions.sql",
        "access_summary.sql",
    ],
)
def test_analytical_sql_files_never_use_select_star(sql_file: str) -> None:
    sql_text = (SQL_DIR / sql_file).read_text(encoding="utf-8")
    assert_safe_query(sql_text)


# ---------------------------------------------------------------------------
# 2. validate_input Lambda
# ---------------------------------------------------------------------------


def test_validate_input_accepts_valid_allowed_bucket() -> None:
    result = validate_scan_input(
        {
            "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
            "inventory_format": "parquet",
        },
        config=TEST_CONFIG,
    )
    assert result["bucket_name"] == "storagestack-sourcebucketddd2130a-jwlvtkenmno2"
    assert result["dry_run"] is True
    assert result["scan_id"].startswith("scan-")


def test_validate_input_rejects_disallowed_bucket() -> None:
    with pytest.raises(InputValidationError, match="ALLOWED_BUCKETS"):
        validate_scan_input({"bucket_name": "unauthorized-prod-bucket"}, config=TEST_CONFIG)


def test_validate_input_rejects_unknown_properties_and_dry_run_false() -> None:
    with pytest.raises(InputValidationError, match="Unexpected input properties"):
        validate_scan_input(
            {
                "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
                "extra_field": "not-allowed",
            },
            config=TEST_CONFIG,
        )

    with pytest.raises(InputValidationError, match="read-only"):
        validate_scan_input(
            {
                "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
                "dry_run": False,
            },
            config=TEST_CONFIG,
        )


# ---------------------------------------------------------------------------
# 3. check_freshness Lambda
# ---------------------------------------------------------------------------


def test_check_freshness_marks_fresh_and_stale_accurately() -> None:
    now = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)

    fresh_event = {
        "scan_id": "scan-1",
        "bucket_name": TEST_CONFIG.source_bucket_name,
        "inventory_timestamp": (now - timedelta(hours=12)).isoformat(),
    }
    fresh_result = evaluate_freshness(fresh_event, config=TEST_CONFIG, now_utc=now)
    assert fresh_result["freshness_status"] == "FRESH"
    assert fresh_result["inventory_age_hours"] == 12.0

    boundary_event = {
        "scan_id": "scan-2",
        "bucket_name": TEST_CONFIG.source_bucket_name,
        "inventory_timestamp": (now - timedelta(hours=48)).isoformat(),
    }
    boundary_result = evaluate_freshness(boundary_event, config=TEST_CONFIG, now_utc=now)
    assert boundary_result["freshness_status"] == "FRESH"
    assert boundary_result["inventory_age_hours"] == 48.0

    stale_event = {
        "scan_id": "scan-3",
        "bucket_name": TEST_CONFIG.source_bucket_name,
        "inventory_timestamp": (now - timedelta(hours=72)).isoformat(),
    }
    stale_result = evaluate_freshness(stale_event, config=TEST_CONFIG, now_utc=now)
    assert stale_result["freshness_status"] == "STALE"
    assert stale_result["inventory_age_hours"] == 72.0


def test_check_freshness_reads_s3_manifest_timestamp() -> None:
    now = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
    manifest_dt = now - timedelta(hours=6)

    class FakePaginator:
        def paginate(self, Bucket: str, Prefix: str) -> list[dict[str, Any]]:
            return [
                {
                    "Contents": [
                        {
                            "Key": f"{Prefix}manifest.json",
                            "LastModified": manifest_dt,
                        }
                    ]
                }
            ]

    class FakeS3Client:
        def get_paginator(self, name: str) -> FakePaginator:
            assert name == "list_objects_v2"
            return FakePaginator()

        def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
            payload = json.dumps(
                {"creationTimestamp": str(int(manifest_dt.timestamp() * 1000))}
            ).encode("utf-8")
            return {"Body": io.BytesIO(payload)}

    result = evaluate_freshness(
        {"scan_id": "scan-s3", "bucket_name": TEST_CONFIG.source_bucket_name},
        s3_adapter=S3Adapter(client=FakeS3Client()),
        config=TEST_CONFIG,
        now_utc=now,
    )
    assert result["freshness_status"] == "FRESH"
    assert result["inventory_age_hours"] == 6.0


# ---------------------------------------------------------------------------
# 4. read_lifecycle_config Lambda
# ---------------------------------------------------------------------------


def test_read_lifecycle_config_handles_no_such_lifecycle_configuration() -> None:
    class FakeS3NoLifecycle:
        def get_bucket_lifecycle_configuration(self, Bucket: str) -> dict[str, Any]:
            raise ClientError(
                {"Error": {"Code": "NoSuchLifecycleConfiguration", "Message": "Not found"}},
                "GetBucketLifecycleConfiguration",
            )

        def get_bucket_versioning(self, Bucket: str) -> dict[str, Any]:
            return {"Status": "Enabled"}

        def get_object_lock_configuration(self, Bucket: str) -> dict[str, Any]:
            raise ClientError(
                {"Error": {"Code": "ObjectLockConfigurationNotFoundError", "Message": "None"}},
                "GetObjectLockConfiguration",
            )

    result = read_bucket_lifecycle(
        {"scan_id": "scan-lc", "bucket_name": TEST_CONFIG.source_bucket_name},
        s3_adapter=S3Adapter(client=FakeS3NoLifecycle()),
        config=TEST_CONFIG,
    )
    assert result["lifecycle_rules"] == []
    assert result["has_lifecycle_configuration"] is False
    assert result["versioning_status"] == "Enabled"
    assert result["object_lock_configuration"] == {"ObjectLockEnabled": "Disabled"}


def test_read_lifecycle_config_supports_fixture_override() -> None:
    conflict_bytes = (FIXTURES_DIR / "lifecycle-conflict.json").read_bytes()

    class FakeS3Fixture:
        def get_object(self, Bucket: str, Key: str) -> dict[str, Any]:
            return {"Body": io.BytesIO(conflict_bytes)}

        def get_bucket_versioning(self, Bucket: str) -> dict[str, Any]:
            return {"Status": "Enabled"}

        def get_object_lock_configuration(self, Bucket: str) -> dict[str, Any]:
            return {"ObjectLockConfiguration": {"ObjectLockEnabled": "Enabled"}}

    result = read_bucket_lifecycle(
        {
            "scan_id": "scan-conflict",
            "bucket_name": TEST_CONFIG.source_bucket_name,
            "lifecycle_fixture_key": "fixtures/lifecycle/lifecycle-conflict.json",
        },
        s3_adapter=S3Adapter(client=FakeS3Fixture()),
        config=TEST_CONFIG,
    )
    assert result["has_lifecycle_configuration"] is True
    assert len(result["lifecycle_rules"]) == 3


# ---------------------------------------------------------------------------
# 5. AthenaAdapter, GlueAdapter & run_athena_queries Lambda
# ---------------------------------------------------------------------------


def test_athena_adapter_rejects_select_star() -> None:
    with pytest.raises(UnsafeQueryError, match="SELECT \\*"):
        assert_safe_query("SELECT * FROM s3_lifecycle_advisor.object_inventory_parquet")


def test_athena_adapter_handles_failed_and_timeout() -> None:
    class FakeFailedAthena:
        def start_query_execution(self, **kwargs: Any) -> dict[str, Any]:
            return {"QueryExecutionId": "qid-fail"}

        def get_query_execution(self, QueryExecutionId: str) -> dict[str, Any]:
            return {
                "QueryExecution": {
                    "Status": {"State": "FAILED", "StateChangeReason": "Syntax error"}
                }
            }

    adapter = AthenaAdapter(client=FakeFailedAthena(), sleep_fn=lambda _: None)
    with pytest.raises(AthenaQueryError, match="FAILED"):
        adapter.run_query(
            "SELECT key FROM s3_lifecycle_advisor.object_inventory_parquet",
            database="s3_lifecycle_advisor",
            workgroup="s3-lifecycle-advisor-workgroup",
        )

    stopped: list[str] = []

    class FakeSlowAthena:
        def start_query_execution(self, **kwargs: Any) -> dict[str, Any]:
            return {"QueryExecutionId": "qid-slow"}

        def get_query_execution(self, QueryExecutionId: str) -> dict[str, Any]:
            return {"QueryExecution": {"Status": {"State": "RUNNING"}}}

        def stop_query_execution(self, QueryExecutionId: str) -> dict[str, Any]:
            stopped.append(QueryExecutionId)
            return {}

    ticks = iter([0.0, 5.0, 15.0])
    slow_adapter = AthenaAdapter(
        client=FakeSlowAthena(),
        sleep_fn=lambda _: None,
        monotonic_fn=lambda: next(ticks),
    )
    with pytest.raises(AthenaQueryTimeoutError, match="timed out"):
        slow_adapter.run_query(
            "SELECT key FROM s3_lifecycle_advisor.object_inventory_parquet",
            database="s3_lifecycle_advisor",
            workgroup="s3-lifecycle-advisor-workgroup",
            timeout_seconds=10,
        )
    assert stopped == ["qid-slow"]


def test_run_athena_queries_returns_typed_results() -> None:
    responses = [
        (
            "qid-1",
            ["storage_class", "object_count", "total_bytes", "total_gib"],
            [["STANDARD", "10", "52428800", "0.048828"]],
        ),
        (
            "qid-2",
            [
                "prefix",
                "key",
                "size",
                "size_mib",
                "last_modified_date",
                "age_days",
                "storage_class",
                "object_lock_mode",
                "object_lock_legal_hold_status",
            ],
            [
                [
                    "reports/",
                    "reports/old/report-001.parquet",
                    "5242880",
                    "5.0",
                    "2026-08-15 10:00:00.000",
                    "121",
                    "STANDARD",
                    "",
                    "OFF",
                ]
            ],
        ),
        (
            "qid-3",
            [
                "prefix",
                "key",
                "noncurrent_version_count",
                "noncurrent_total_bytes",
                "noncurrent_total_gib",
                "oldest_noncurrent_date",
                "newest_noncurrent_date",
            ],
            [
                [
                    "logs/",
                    "logs/old/app.log",
                    "7",
                    "7340032",
                    "0.006836",
                    "2026-08-10 08:00:00.000",
                    "2026-10-10 08:00:00.000",
                ]
            ],
        ),
        (
            "qid-4",
            [
                "prefix",
                "configuration_id",
                "storage_class",
                "latest_object_count",
                "small_object_count",
                "object_lock_count",
                "legal_hold_count",
                "total_retrieval_requests",
                "total_retrieved_bytes",
                "has_access_evidence",
            ],
            [
                ["reports/", "reports-standard-analysis", "STANDARD", "3", "0", "0", "0", "1", "524288", "true"],
                ["small/", "none", "STANDARD", "1", "1", "0", "0", None, None, "false"],
            ],
        ),
    ]

    class FakeAthenaClient:
        def __init__(self) -> None:
            self._idx = 0
            self._by_id: dict[str, tuple[list[str], list[list[str | None]]]] = {}

        def start_query_execution(self, **kwargs: Any) -> dict[str, Any]:
            qid, cols, rows = responses[self._idx]
            self._idx += 1
            self._by_id[qid] = (cols, rows)
            return {"QueryExecutionId": qid}

        def get_query_execution(self, QueryExecutionId: str) -> dict[str, Any]:
            return {
                "QueryExecution": {
                    "Status": {"State": "SUCCEEDED"},
                    "Statistics": {"DataScannedInBytes": 1024, "EngineExecutionTimeInMillis": 150},
                }
            }

        def get_query_results(self, QueryExecutionId: str) -> dict[str, Any]:
            cols, rows = self._by_id[QueryExecutionId]
            header_row = {"Data": [{"VarCharValue": c} for c in cols]}
            data_rows = [
                {"Data": [({} if cell is None else {"VarCharValue": cell}) for cell in row]}
                for row in rows
            ]
            return {
                "ResultSet": {
                    "ResultSetMetadata": {"ColumnInfo": [{"Name": c} for c in cols]},
                    "Rows": [header_row, *data_rows],
                }
            }

    adapter = AthenaAdapter(client=FakeAthenaClient(), sleep_fn=lambda _: None)
    output = execute_analytics_queries(
        {
            "scan_id": "scan-athena",
            "bucket_name": TEST_CONFIG.source_bucket_name,
            "inventory_format": "parquet",
        },
        athena_adapter=adapter,
        config=TEST_CONFIG,
    )
    assert output["athena_query_ids"] == {
        "storage_by_class": "qid-1",
        "old_objects": "qid-2",
        "noncurrent_versions": "qid-3",
        "access_summary": "qid-4",
    }
    assert output["athena_results"]["storage_by_class"][0]["object_count"] == 10
    assert output["athena_results"]["noncurrent_versions"][0]["noncurrent_version_count"] == 7
    assert output["athena_results"]["access_summary"][0]["has_access_evidence"] is True
    assert output["athena_results"]["access_summary"][1]["total_retrieval_requests"] is None
    assert output["athena_results"]["access_summary"][1]["has_access_evidence"] is False


def test_glue_adapter_reads_database_and_tables() -> None:
    class FakeGluePaginator:
        def paginate(self, DatabaseName: str) -> list[dict[str, Any]]:
            return [{"TableList": [{"Name": "object_inventory_parquet"}]}]

    class FakeGlueClient:
        def get_database(self, Name: str) -> dict[str, Any]:
            return {"Database": {"Name": Name}}

        def get_table(self, DatabaseName: str, Name: str) -> dict[str, Any]:
            return {"Table": {"DatabaseName": DatabaseName, "Name": Name}}

        def get_paginator(self, op: str) -> FakeGluePaginator:
            return FakeGluePaginator()

    glue = GlueAdapter(client=FakeGlueClient())
    assert glue.get_database("s3_lifecycle_advisor")["Name"] == "s3_lifecycle_advisor"
    assert glue.get_table("s3_lifecycle_advisor", "object_inventory_parquet")["Name"] == "object_inventory_parquet"
    assert len(glue.list_tables("s3_lifecycle_advisor")) == 1
