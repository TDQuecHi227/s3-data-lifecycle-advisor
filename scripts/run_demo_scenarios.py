"""Trigger and verify the 4 end-to-end AWS Step Functions demo scenarios in us-east-1."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import boto3

DEFAULT_REGION = "us-east-1"
DEFAULT_SOURCE_BUCKET = "storagestack-sourcebucketddd2130a-jwlvtkenmno2"
DEFAULT_STATE_MACHINE_NAME = "s3-data-lifecycle-advisor"


def _resolve_state_machine_arn(sfn_client: Any, name: str) -> str:
    paginator = sfn_client.get_paginator("list_state_machines")
    for page in paginator.paginate():
        for sm in page.get("stateMachines", []):
            if sm.get("name") == name:
                return str(sm["stateMachineArn"])
    raise RuntimeError(f"State machine {name!r} not found. Deploy WorkflowStack first.")


def build_demo_payloads(bucket_name: str, now_utc: datetime | None = None) -> list[tuple[str, dict[str, Any]]]:
    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    fresh_ts = (now - timedelta(hours=4)).isoformat().replace("+00:00", "Z")
    stale_ts = (now - timedelta(hours=120)).isoformat().replace("+00:00", "Z")
    suffix = now.strftime("%Y%m%d-%H%M%S")

    return [
        (
            "1_valid_recommend",
            {
                "scan_id": f"SCAN-VALID-{suffix}",
                "bucket_name": bucket_name,
                "inventory_format": "parquet",
                "inventory_timestamp": fresh_ts,
                "requested_by": "tv4-demo:prefix=reports/",
            },
        ),
        (
            "2_small_object_reject",
            {
                "scan_id": f"SCAN-SMALL-{suffix}",
                "bucket_name": bucket_name,
                "inventory_format": "parquet",
                "inventory_timestamp": fresh_ts,
                "requested_by": "tv4-demo:prefix=small/",
            },
        ),
        (
            "3_object_lock_escalate",
            {
                "scan_id": f"SCAN-LOCK-{suffix}",
                "bucket_name": bucket_name,
                "inventory_format": "parquet",
                "inventory_timestamp": fresh_ts,
                "requested_by": "tv4-demo:prefix=archive/",
            },
        ),
        (
            "4_stale_inventory",
            {
                "scan_id": f"SCAN-STALE-{suffix}",
                "bucket_name": bucket_name,
                "inventory_format": "parquet",
                "inventory_timestamp": stale_ts,
                "requested_by": "tv4-demo:stale-check",
            },
        ),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description="Execute the 4 S3 Lifecycle Advisor demo scenarios.")
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--source-bucket", default=DEFAULT_SOURCE_BUCKET)
    parser.add_argument("--state-machine-name", default=DEFAULT_STATE_MACHINE_NAME)
    parser.add_argument("--timeout-seconds", type=int, default=240)
    args = parser.parse_args()

    sfn = boto3.client("stepfunctions", region_name=args.region)
    sm_arn = _resolve_state_machine_arn(sfn, args.state_machine_name)
    print(f"Using State Machine: {sm_arn}\n")

    for label, payload in build_demo_payloads(args.source_bucket):
        exec_name = f"{label}-{int(time.time())}"[:80]
        started = sfn.start_execution(
            stateMachineArn=sm_arn,
            name=exec_name,
            input=json.dumps(payload),
        )
        exec_arn = started["executionArn"]
        print(f"[{label}] Started execution: {exec_arn}")

        deadline = time.time() + args.timeout_seconds
        while time.time() < deadline:
            desc = sfn.describe_execution(executionArn=exec_arn)
            status = desc["status"]
            if status == "RUNNING":
                time.sleep(3)
                continue
            print(f"[{label}] Status: {status}")
            if status == "SUCCEEDED" and desc.get("output"):
                out = json.loads(desc["output"])
                print(f"  Decision:   {out.get('decision')}")
                print(f"  Report URI: {out.get('report_s3_uri')}\n")
            else:
                print(f"  Error/Cause: {desc.get('error')} — {desc.get('cause')}\n")
            break


if __name__ == "__main__":
    main()
