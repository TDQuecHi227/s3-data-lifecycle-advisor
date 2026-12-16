# S3 Data Lifecycle Advisor with Amazon Bedrock

Team `5ChangLinhNguLam` — Region `us-east-1`

## 1. Problem Statement

Teams that keep growing S3 buckets usually leave every object in `STANDARD` because moving data safely is hard. Four specific traps make naive automation risky:

1. **Age is not access.** `LastModifiedDate` from S3 Inventory says when an object was written, not how often it is read. Archiving by age alone can cause retrieval fees and restore delays for files that are read often but never modified.
2. **Small-object trap.** Transitions for objects under 128 KiB are blocked by default, because per-object transition cost and storage overhead can make the saving negative.
3. **Destructive API behavior.** `PutBucketLifecycleConfiguration` replaces the whole existing configuration. New rules must be merged and conflict-checked, not written blindly.
4. **Untrusted input.** Object keys and tags are attacker-controllable text. An AI model with write permissions on production is an operational risk.

## 2. Proposed Solution

A read-only advisor that produces evidence-backed recommendations and leaves every decision to a human.

- **Evidence:** S3 Inventory (Parquet, daily) for metadata, S3 Storage Class Analysis for access patterns, and the bucket's existing lifecycle rules, cataloged in AWS Glue and queried with Amazon Athena.
- **Deterministic Rule Engine (AWS Lambda):** enforces the 128 KiB threshold, minimum storage durations (30 / 90 / 180 days), Object Lock and Legal Hold escalation, noncurrent-version and multipart-upload checks, and lifecycle conflict detection with a merge diff.
- **AI explanation (Amazon Bedrock, `global.amazon.ergo-1.0`):** receives only aggregated, redacted summaries and returns a JSON object that must pass strict schema validation (7 fields, no extra properties). A policy gate means the model can never upgrade a Rule Engine `ESCALATE` or `REJECT` to `RECOMMEND`. Invalid output goes to `NEEDS_REVIEW`.
- **Human in the loop:** reports are written to a dedicated Report bucket and sent by Amazon SNS. No IAM role has `s3:DeleteObject` or `s3:PutBucketLifecycleConfiguration` on the source bucket.

Four boundaries separate the system: Source data, Analytics data, Orchestration & AI, and Human approval.

## 3. End-to-End Workflow

Orchestrated by AWS Step Functions (EventBridge Scheduler optional):

1. **ValidateInput** — schema check and bucket allow-list.
2. **CheckFreshness** — inventory older than 48 h is `STALE` and goes straight to a stale report.
3. **RunAthenaQueries** — read-only, explicit-column queries with timeouts.
4. **ReadLifecycleConfig** — existing rules; a missing configuration is handled as empty.
5. **NormalizeEvidence** — builds the evidence bundle, redacts sensitive and prompt-injection strings.
6. **EvaluateRules** — Rule Engine plus lifecycle merge and diff.
7. **CallBedrockAdvisor** and **ValidateAdvisorOutput** — explanation, schema check, policy gate.
8. **GenerateReport** and **SNS notification** — JSON and Markdown report under `reports/<scan_id>/`, email with risk and `Approval: REQUIRED`.

Every step has bounded retries and a catch path. Ten custom CloudWatch metrics (scans started, succeeded, failed, stale inventory, recommendations, escalations, schema failures, Athena failures, Bedrock throttles, lifecycle conflicts) feed a dashboard.

**Verified on AWS (six demo scenarios):**

| Scenario | Result |
|---|---|
| Valid candidate under `reports/old/` | `RECOMMEND` STANDARD_IA |
| 4 KB object | `REJECT` (below 128 KiB) |
| Object Lock / Legal Hold | `ESCALATE` |
| Lifecycle conflict (IA at 30 days vs Glacier at 10 days) | `ESCALATE` with `TRANSITION_CONFLICT` |
| Inventory older than 48 h | `STALE` |
| Production safety | Source bucket unchanged (same objects, no lifecycle rule written), SNS delivered with no failures |

The automated test suite (unit, integration, security, failure) also asserts zero mutation API calls, including for prompt-injection input.

## 4. Additional (Optional)

- **Infrastructure as code:** AWS CDK in Python, six stacks (Storage, IAM, Analytics, Notification, Workflow, Observability). CI is defined in `buildspec.yml` (compile, JSON checks, `pytest`, `cdk synth`).
- **Least privilege:** three dedicated roles with no destructive permissions; all buckets encrypted (SSE-S3), Block Public Access on, TLS enforced.
- **Clean-up:** `scripts/cleanup.py` is dry-run by default and removes every resource, including all object versions in the retained buckets, to avoid cost after the demo.
- **Known limits:** MVP covers one sample source bucket. Bedrock is invoked in `us-west-1` through a cross-region inference profile while all other resources are in `us-east-1`. Cost figures use an Amazon Nova model as the token-price reference because `Ergo-1.0` was not listed in the Pricing Calculator.

## 5. Cost

Estimated with the AWS Pricing Calculator (`us-east-1`) for about 100 scans per month:

| Service | Monthly usage | USD / month |
|---|---|---:|
| Amazon S3 (4 buckets) | 10 GB Standard, 1,000 PUT/LIST, 5,000 GET | 0.24 |
| Amazon Athena | 100 queries, about 1 GB scanned (Parquet) | 0.00 |
| AWS Lambda | 1,000 requests, 256 MB, 2 s | 0.00 (Free Tier) |
| AWS Step Functions | 1,200 transitions | 0.00 (Free Tier) |
| Amazon Bedrock | about 1,000 input + 500 output tokens per scan (Nova reference) | 0.32 |
| Amazon SNS | 100 email notifications | 0.00 |
| **Total** | Upfront $0.00 | **0.56 (12 months: 6.72)** |

Cost controls: Parquet plus selective filters in Athena, 30-day expiration on Inventory and Query Results buckets, summarized JSON only (no raw CSV) sent to Bedrock at `temperature=0.0`, and Storage Class Analysis scoped by prefix and tag. The operating cost is negligible next to the savings possible on terabyte-scale buckets.
