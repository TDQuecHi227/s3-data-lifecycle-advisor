---
title: "Clean-up"
date: 2026-12-16
weight: 9
chapter: false
pre: " <b> 5.9. </b> "
---

Every bucket in this project uses `RemovalPolicy.RETAIN` and the source bucket is versioned, so deleting a stack alone leaves data (and cost) behind. Use the clean-up script; it is **dry-run by default**.

#### 1. Preview

```powershell
python scripts/cleanup.py --profile tv5
```

#### 2. Delete for real

```powershell
python scripts/cleanup.py --profile tv5 --execute
```

The script waits 5 seconds, then:

1. Stops running Step Functions executions.
2. Empties the four buckets, including every object version and delete marker.
3. Deletes the CloudFormation stacks in reverse order: Observability, Workflow, Notification, Analytics, IAM, Storage.
4. Sweeps leftovers created by hand during the labs: Lambda functions, state machine, schedule, SNS topic, Glue database and tables, Athena workgroup, IAM roles.
5. Deletes the now-empty buckets, the CloudWatch log groups and the dashboard.

Optional flags: `--kms-key-id <id>` schedules a KMS key for deletion (7 days), `--include-bootstrap` also removes the CDK bootstrap stack.

#### Safety

- It refuses to run in any account other than the project account unless you pass `--allow-other-account`.
- It only touches the four project buckets (or buckets you pass with `--bucket`).
- Objects protected by Object Lock or Legal Hold cannot be deleted; the script lists each failed key at the end instead of hiding it.

#### 3. Verify

```powershell
aws s3 ls --profile tv5
aws cloudformation list-stacks --profile tv5 --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE
```

Neither list should show project resources. Finally, check the Billing console the next day.
