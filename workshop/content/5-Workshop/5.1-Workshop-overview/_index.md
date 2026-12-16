---
title: "Overview & Architecture"
date: 2026-12-16
weight: 1
chapter: false
pre: " <b> 5.1. </b> "
---

#### Problem

- `LastModifiedDate` from S3 Inventory is **age**, not **access**. Moving data by age alone can cause retrieval fees and restore delays.
- Objects under **128 KiB** are not transitioned by default; forcing them can cost more than it saves.
- `PutBucketLifecycleConfiguration` **replaces** the whole configuration; new rules must be merged and conflict-checked.
- Object keys and tags are **untrusted input** (prompt injection).

#### Four boundaries

| Boundary | Resources | Rule |
|---|---|---|
| Source data | `SourceBucket` (versioning, Block Public Access, SSE-S3) | Advisor roles can only read metadata and configuration |
| Analytics data | `InventoryBucket`, `QueryResultsBucket`, Glue Data Catalog, Athena Workgroup | Inventory and query results expire after 30 days |
| Orchestration & AI | Step Functions, 9 Lambda functions, Amazon Bedrock (`global.amazon.ergo-1.0`) | Only normalized, redacted summaries reach the model |
| Human approval | `ReportBucket` (`reports/*`), Amazon SNS | A person reviews every recommendation |

#### Data flow (Step Functions)

`ValidateInput` → `CheckFreshness` → (`STALE` → report) → `RunAthenaQueries` → `ReadLifecycleConfig` → `NormalizeEvidence` → `EvaluateRules` → `CallBedrockAdvisor` → `ValidateAdvisorOutput` → `PolicyGate` → `GenerateReport` → SNS email.

#### Safety principles

1. **Deterministic first:** size threshold, minimum storage duration (30 / 90 / 180 days), Object Lock / Legal Hold and lifecycle conflicts are decided in code, not by the model.
2. **Schema-gated AI:** the model must return exactly 7 fields; anything else becomes `NEEDS_REVIEW`.
3. **No upgrade:** the policy gate never turns a Rule Engine `ESCALATE` or `REJECT` into `RECOMMEND`.
4. **Least privilege:** no role has `s3:DeleteObject` or `s3:PutBucketLifecycleConfiguration` on the source bucket.
5. **Infrastructure as code:** AWS CDK (Python) with six stacks: Storage, IAM, Analytics, Notification, Workflow, Observability.

{{% notice note %}}
Amazon Bedrock is called in `us-west-1` through a cross-region inference profile; every other resource is in `us-east-1`.
{{% /notice %}}
