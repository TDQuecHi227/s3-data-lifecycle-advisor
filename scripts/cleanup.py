#!/usr/bin/env python3
"""Tear down every AWS resource created by S3 Data Lifecycle Advisor.

SAFE BY DEFAULT: without --execute the script only prints what it WOULD do.

Order:
  1. Stop running Step Functions executions
  2. Empty the 4 buckets (all object versions + delete markers; buckets are RETAIN)
  3. Delete CloudFormation stacks (Workflow, Notification, Analytics, Iam, Storage)
  4. Sweep leftovers created by hand during labs (Lambdas, state machine, schedule,
     SNS topic, Glue DB/tables, Athena workgroup, roles) - by exact name, NotFound ignored
  5. Delete the (now empty) buckets, CloudWatch log groups and dashboard
  6. Optionally schedule KMS key deletion (--kms-key-id) and remove CDK bootstrap (--include-bootstrap)

Only the buckets listed below (or passed via --bucket) are ever touched.

Usage (PowerShell):
  python scripts/cleanup.py --profile tv5                 # dry run
  python scripts/cleanup.py --profile tv5 --execute       # really delete
"""
from __future__ import annotations

import argparse
import sys
import time
from typing import Any, Callable

import boto3
from botocore.exceptions import ClientError, WaiterError

REGION = "us-east-1"
EXPECTED_ACCOUNT = "800380166436"

BUCKETS = [
    "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
    "storagestack-inventorybucketa869b8cb-avjp9csg1wtb",
    "storagestack-queryresultsbucketa33a3e24-erkccdblo22b",
    "storagestack-reportbucket577f0fcd-lqpkwhavoozh",
]

# Reverse dependency order (WorkflowStack needs NotificationStack; IamStack needs StorageStack).
STACKS = ["ObservabilityStack", "WorkflowStack", "NotificationStack", "AnalyticsStack", "IamStack", "StorageStack"]

LAMBDAS = [
    "s3-lifecycle-advisor-validate-input",
    "s3-lifecycle-advisor-check-freshness",
    "s3-lifecycle-advisor-read-lifecycle-config",
    "s3-lifecycle-advisor-run-athena-queries",
    "s3-lifecycle-advisor-normalize-evidence",
    "s3-lifecycle-advisor-evaluate-rules",
    "s3-lifecycle-advisor-bedrock-advisor",
    "s3-lifecycle-advisor-validate-advisor-output",
    "s3-lifecycle-advisor-generate-report",
]
STATE_MACHINE = "s3-data-lifecycle-advisor"
SCHEDULE = "s3-lifecycle-advisor-weekly-scan"
SNS_TOPIC = "s3-lifecycle-advisor"
GLUE_DB = "s3_lifecycle_advisor"
GLUE_TABLES = ["object_inventory_csv", "object_inventory_parquet", "storage_class_analysis_csv"]
WORKGROUP = "s3-lifecycle-advisor-workgroup"
ROLES = [
    "S3DataLifecycleAdvisorLifecycleReader",
    "S3DataLifecycleAdvisorInventoryAnalyticsReader",
    "S3DataLifecycleAdvisorBedrockAdvisor",
]
DASHBOARD = "S3DataLifecycleAdvisor"  # TV5 CloudWatch dashboard name

NOT_FOUND_CODES = {
    "NoSuchBucket", "NoSuchEntity", "ResourceNotFoundException", "EntityNotFoundException",
    "NotFound", "404", "InvalidRequestException", "ValidationError", "StateMachineDoesNotExist",
    "NoSuchKey", "ResourceNotFound",
}


class Runner:
    """Executes (or just prints) mutating actions and counts outcomes."""

    def __init__(self, execute: bool, log: Callable[[str], None] = print) -> None:
        self.execute = execute
        self.log = log
        self.done = 0
        self.skipped = 0
        self.errors: list[str] = []

    def act(self, description: str, fn: Callable[[], Any]) -> Any:
        if not self.execute:
            self.log(f"  [dry-run] {description}")
            return None
        try:
            result = fn()
            self.log(f"  [done]    {description}")
            self.done += 1
            return result
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in NOT_FOUND_CODES:
                self.log(f"  [absent]  {description}")
                self.skipped += 1
                return None
            self.log(f"  [ERROR]   {description}: {code} {exc}")
            self.errors.append(f"{description}: {code}")
            return None


def empty_bucket(s3: Any, bucket: str, run: Runner) -> int:
    """Delete every object version and delete marker. Returns number of keys handled."""
    count = 0
    try:
        paginator = s3.get_paginator("list_object_versions")
        for page in paginator.paginate(Bucket=bucket):
            items = [
                {"Key": v["Key"], "VersionId": v["VersionId"]}
                for v in page.get("Versions", []) + page.get("DeleteMarkers", [])
            ]
            for i in range(0, len(items), 1000):
                batch = items[i : i + 1000]
                count += len(batch)
                res = run.act(
                    f"delete {len(batch)} versions from s3://{bucket}",
                    lambda b=batch: s3.delete_objects(Bucket=bucket, Delete={"Objects": b, "Quiet": True}),
                )
                for err in (res or {}).get("Errors", []):
                    # Object Lock / Legal Hold shows up here as AccessDenied.
                    run.errors.append(f"s3://{bucket}/{err.get('Key')}: {err.get('Code')} {err.get('Message')}")
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") in NOT_FOUND_CODES:
            run.log(f"  [absent]  bucket {bucket}")
        else:
            raise
    return count


def stop_executions(sfn: Any, run: Runner) -> None:
    arns = [m["stateMachineArn"] for m in sfn.list_state_machines().get("stateMachines", []) if m["name"] == STATE_MACHINE]
    for arn in arns:
        for ex in sfn.list_executions(stateMachineArn=arn, statusFilter="RUNNING").get("executions", []):
            run.act(f"stop execution {ex['name']}", lambda e=ex: sfn.stop_execution(executionArn=e["executionArn"]))


def delete_stacks(cfn: Any, run: Runner, wait: bool = True) -> None:
    for name in STACKS:
        try:
            status = cfn.describe_stacks(StackName=name)["Stacks"][0]["StackStatus"]
        except ClientError:
            run.log(f"  [absent]  stack {name}")
            continue
        run.act(f"delete stack {name} (status {status})", lambda n=name: cfn.delete_stack(StackName=n))
        if run.execute and wait:
            try:
                cfn.get_waiter("stack_delete_complete").wait(StackName=name, WaiterConfig={"Delay": 10, "MaxAttempts": 60})
            except WaiterError as exc:
                run.errors.append(f"stack {name} did not delete cleanly: {exc}")


def sweep_leftovers(session: Any, account: str, run: Runner) -> None:
    region = session.region_name
    lam, sfn, sns, glue, athena, iam, sch = (
        session.client(x) for x in ("lambda", "stepfunctions", "sns", "glue", "athena", "iam", "scheduler")
    )
    run.act(f"delete schedule {SCHEDULE}", lambda: sch.delete_schedule(Name=SCHEDULE))
    sm_arn = f"arn:aws:states:{region}:{account}:stateMachine:{STATE_MACHINE}"
    run.act(f"delete state machine {STATE_MACHINE}", lambda: sfn.delete_state_machine(stateMachineArn=sm_arn))
    for fn in LAMBDAS:
        run.act(f"delete lambda {fn}", lambda f=fn: lam.delete_function(FunctionName=f))
    run.act(f"delete SNS topic {SNS_TOPIC}", lambda: sns.delete_topic(TopicArn=f"arn:aws:sns:{region}:{account}:{SNS_TOPIC}"))
    for t in GLUE_TABLES:
        run.act(f"delete glue table {t}", lambda x=t: glue.delete_table(DatabaseName=GLUE_DB, Name=x))
    run.act(f"delete glue database {GLUE_DB}", lambda: glue.delete_database(Name=GLUE_DB))
    run.act(f"delete athena workgroup {WORKGROUP}", lambda: athena.delete_work_group(WorkGroup=WORKGROUP, RecursiveDeleteOption=True))
    for role in ROLES:
        def _drop(r=role):
            for p in iam.list_role_policies(RoleName=r)["PolicyNames"]:
                iam.delete_role_policy(RoleName=r, PolicyName=p)
            for p in iam.list_attached_role_policies(RoleName=r)["AttachedPolicies"]:
                iam.detach_role_policy(RoleName=r, PolicyArn=p["PolicyArn"])
            iam.delete_role(RoleName=r)
        run.act(f"delete IAM role {role}", _drop)


def delete_buckets_and_logs(session: Any, buckets: list[str], run: Runner) -> None:
    s3, logs, cw = session.client("s3"), session.client("logs"), session.client("cloudwatch")
    for b in buckets:
        run.act(f"delete bucket {b}", lambda x=b: s3.delete_bucket(Bucket=x))
    groups = [f"/aws/lambda/{fn}" for fn in LAMBDAS] + [f"/aws/vendedlogs/states/{STATE_MACHINE}"]
    for g in groups:
        run.act(f"delete log group {g}", lambda x=g: logs.delete_log_group(logGroupName=x))
    run.act(f"delete dashboard {DASHBOARD}", lambda: cw.delete_dashboards(DashboardNames=[DASHBOARD]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile")
    ap.add_argument("--region", default=REGION)
    ap.add_argument("--execute", action="store_true", help="really delete (default: dry run)")
    ap.add_argument("--bucket", action="append", help="override bucket list (repeatable)")
    ap.add_argument("--kms-key-id", help="schedule this KMS key for deletion (7 days)")
    ap.add_argument("--include-bootstrap", action="store_true", help="also delete the CDKToolkit bootstrap stack")
    ap.add_argument("--allow-other-account", action="store_true", help=f"skip the account check ({EXPECTED_ACCOUNT})")
    args = ap.parse_args(argv)

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    account = session.client("sts").get_caller_identity()["Account"]
    if account != EXPECTED_ACCOUNT and not args.allow_other_account:
        print(f"Refusing: running in account {account}, expected {EXPECTED_ACCOUNT}.", file=sys.stderr)
        return 2

    buckets = args.bucket or BUCKETS
    run = Runner(args.execute)
    print(f"Account {account}, region {args.region}, mode {'EXECUTE' if args.execute else 'DRY-RUN'}")
    if args.execute:
        print("Starting in 5 seconds - Ctrl+C to abort...")
        time.sleep(5)

    print("1. Stop running executions");   stop_executions(session.client("stepfunctions"), run)
    print("2. Empty buckets")
    s3 = session.client("s3")
    for b in buckets:
        n = empty_bucket(s3, b, run)
        print(f"  {b}: {n} versions/markers")
    print("3. Delete CloudFormation stacks"); delete_stacks(session.client("cloudformation"), run)
    print("4. Sweep hand-made leftovers");   sweep_leftovers(session, account, run)
    print("5. Delete buckets, logs, dashboard"); delete_buckets_and_logs(session, buckets, run)
    if args.kms_key_id:
        print("6. KMS")
        run.act(f"schedule deletion of key {args.kms_key_id}",
                lambda: session.client("kms").schedule_key_deletion(KeyId=args.kms_key_id, PendingWindowInDays=7))
    if args.include_bootstrap:
        print("7. CDK bootstrap (staging bucket must be emptied manually if versioned)")
        run.act("delete stack CDKToolkit", lambda: session.client("cloudformation").delete_stack(StackName="CDKToolkit"))

    print(f"\nDone: {run.done} actions, {run.skipped} already absent, {len(run.errors)} errors")
    for e in run.errors:
        print(f"  ! {e}")
    if not args.execute:
        print("Dry run only. Re-run with --execute to delete.")
    return 1 if run.errors else 0


if __name__ == "__main__":
    sys.exit(main())
