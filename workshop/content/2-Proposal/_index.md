---
title: "Proposal"
date: 2026-12-16
weight: 2
chapter: false
pre: " <b> 2. </b> "
---

## 1. Problem Overview & Proposed Solution

### 1.1. Project Title
- **English Title:** S3 Data Lifecycle Advisor with Amazon Bedrock
- **Vietnamese Title:** Thiết kế hệ thống trợ lý tối ưu vòng đời dữ liệu trên Amazon S3
- **Team:** `5ChangLinhNguLam`
  - Trần Đào Quốc Huy — `23110230`
  - Nguyễn Vũ Quân — `23110294`
  - Lê Vĩnh Thụy — `23110337`
  - Nguyễn Đình Huy — `23110223`
  - Dương Minh Tâm — `23110311`
- **Deployment Region:** `us-east-1` (US East — N. Virginia)

### 1.2. Proposed Solution
**S3 Data Lifecycle Advisor** analyzes object metadata and access-pattern evidence across Amazon S3 buckets to recommend cost-effective Storage Classes and Lifecycle Policies under a strict **Human-in-the-loop** model:
- **Data Collection & Analytics:** Combines **S3 Inventory** (scheduled object metadata), **S3 Storage Class Analysis** (CSV access-pattern exports), and **GetBucketLifecycleConfiguration** (existing rules), cataloged via **AWS Glue Data Catalog** and queried using **Amazon Athena**.
- **Deterministic Safety (Rule Engine):** Technical constraints (`128 KiB` minimum object size, object age, minimum storage durations, **Object Lock / Legal Hold**, **noncurrent versions**, and rule conflict detection) are evaluated deterministically in **AWS Lambda**, orchestrated by **AWS Step Functions**.
- **AI Explanation:** **Amazon Bedrock Runtime (`global.amazon.ergo-1.0`)** receives only aggregated summaries (never raw object bodies) to explain trade-offs, list caveats, and output schema-validated JSON.
- **Reporting & Approval:** Reports are stored in a dedicated S3 Report Bucket and delivered via **Amazon SNS** for human review. The system **never automatically deletes objects or mutates production Lifecycle Configurations**.

## 2. Objectives & Project Scope

### 2.1. Objectives
1. Automate scheduled S3 metadata and governance analysis via AWS Step Functions.
2. Strictly separate age evidence (`LastModifiedDate`) from access-pattern evidence (`Storage Class Analysis` / logs) to prevent unsafe transitions.
3. Generate evidence-backed recommendations (`evidence_refs`), risk ratings, and merged lifecycle diffs instead of overwriting existing policies.
4. Enforce infrastructure-level safety via Read-Only IAM roles and strict JSON Schema validation on AI outputs.

### 2.2. MVP Scope (In-Scope)
- Analyze **01 sample Source Bucket** covering 3 core transition recommendations:
  1. Bucket with no Lifecycle Configuration (`MISSING_LIFECYCLE`).
  2. Objects `>= 128 KiB`, age `>= 30 days`, currently in `STANDARD` with low access evidence → recommend `STANDARD_IA` or `INTELLIGENT_TIERING`.
  3. Long-term, rarely accessed archive groups after retention and Object Lock verification → recommend `GLACIER` (90-day min) or `DEEP_ARCHIVE` (180-day min).
- Two governance checks: **Abort Incomplete Multipart Uploads** and **Noncurrent Version Policy** for versioned buckets.
- Built-in **Inventory Freshness** check (`STALE` > 48 hours) and **Lifecycle Conflict** detection (`LIFECYCLE_CONFLICT`).

### 2.3. Out-of-Scope (MVP)
- No automatic `s3:DeleteObject` or `s3:PutBucketLifecycleConfiguration` execution on production buckets.
- No reading of S3 object contents/bodies and no ungrounded LLM pricing calculations.
- No S3 Batch Operations, Bedrock Knowledge Bases, EKS, RDS, or OpenSearch in MVP.

## 3. Specific Problems to Solve

1. **Conflating `S3 Inventory` with Access Frequency:** Using `LastModifiedDate` alone to move objects to Glacier risks high retrieval fees and restore delays for frequently read, unmodified files.
2. **Small Object Transition Trap (`< 128 KiB`):** Since September 2024, S3 blocks default transitions for objects under `128 KiB` because per-object transition fees and storage overhead can result in negative savings.
3. **Destructive Replace Behavior of `PutBucketLifecycleConfiguration`:** Calling this API replaces the entire existing configuration; rules must be parsed, conflict-checked, and merged via diff.
4. **Data Security & Prompt Injection:** Object keys and tags are untrusted inputs; granting mutation permissions to an LLM creates severe operational risk.

## 4. System Architecture, Data Flow & 5 AWS Well-Architected Pillars

### 4.1. Four Security Boundaries

![Architecture](/images/2-Proposal/architecture.png)


Deployed in `us-east-1`, the system is isolated into 4 security boundaries:
1. **Source Data Boundary (`SourceBucket`):** Versioning, Block Public Access, and encryption enabled; advisor has metadata/config read-only access.
2. **Analytics Data Boundary (`InventoryBucket`, `QueryResultsBucket`):** Stores Parquet Inventory, CSV SCA exports, and Athena results with a 30-day expiration lifecycle.
3. **Orchestration & AI Boundary (`Step Functions`, `Lambda`, `Bedrock Ergo-1.0`):** Processes only normalized summaries (`evidence-bundle.json`), guarded by `Schema Validator` and `Policy Gate`.
4. **Human Approval Boundary (`ReportBucket`, `Amazon SNS`):** Writes reports to `ReportBucket/reports/*` and notifies operators for manual approval.

### 4.2. Alignment with the 5 AWS Well-Architected Pillars

| Pillar | Implementation in S3 Data Lifecycle Advisor |
| :--- | :--- |
| **1. Operational Excellence** | Infrastructure managed as code via **AWS CDK (Python)** (`StorageStack`, `IamStack`, `AnalyticsStack`, `WorkflowStack`), automated CI checks (`buildspec.yml` with `pytest`, `cdk synth`, JSON validation), and structured CloudWatch JSON logging. |
| **2. Security** | Isolated buckets with `BlockPublicAccess.BLOCK_ALL`, `enforce_ssl=True`, and SSE-S3 encryption. **IAM Least Privilege** across 3 dedicated roles with zero destructive permissions (`DeleteObject`, `PutBucketLifecycleConfiguration` denied/omitted). Prompt injection defense via prompt isolation + JSON Schema validation. |
| **3. Reliability** | **AWS Step Functions** with bounded `Retry` (exponential backoff) and `Catch` blocks; automatic `STALE` inventory guard (> 48h); graceful handling of `NoSuchLifecycleConfiguration`. |
| **4. Performance Efficiency** | **Parquet** inventory format + column/predicate filtering in **Athena Workgroup** to minimize bytes scanned; serverless compute (Lambda + Step Functions) scaling on demand. |
| **5. Cost Optimization** | Only aggregated JSON summaries are sent to **Amazon Bedrock** (`temperature=0.0`); 30-day expiration rules on `InventoryBucket` and `QueryResultsBucket`; prefix (`reports/`) and tag (`data-class=archive`) scoped Storage Class Analysis. |

## 5. Implementation Plan & Team Allocation (`Nov 30 – Dec 20, 2026`)

| Member | Role | Core Responsibilities |
| :--- | :--- | :--- |
| **Trần Đào Quốc Huy** (`23110230`) | Team Lead / Cloud Architect, IaC & Proposal | `StorageStack`, `IamStack`, S3 Inventory/SCA config in `us-east-1`; draw.io `.xml` diagram; full bilingual Proposal; final FCAJ Submission. |
| **Nguyễn Vũ Quân** (`23110294`) | Data & Analytics Engineer | `fixtures/` (CSV/Parquet/JSON), Glue Data Catalog, Athena Workgroup, SQL queries, 4 input Lambdas; Workshop Part 1 & Blog #1. |
| **Lê Vĩnh Thụy** (`23110337`) | Backend / Rule Engine | Deterministic Rule Engine, Lifecycle Merge/Diff, `normalize_evidence` & `evaluate_rules` Lambdas, `pytest` unit tests; Workshop Part 2 & Blog #2. |
| **Nguyễn Đình Huy** (`23110223`) | AI & Workflow Engineer | 4 JSON Schemas, Bedrock (`Ergo-1.0`) + Schema Validator, Step Functions ASL, `generate_report` & SNS; Workshop Part 3 & Blog #3. |
| **Dương Minh Tâm** (`23110311`) | FinOps, QA & Integrator | CloudWatch Dashboard, `buildspec.yml`, Integration/Security/Failure tests, Clean-up; bilingual Workshop integration, `.md` summary & Demo video. |

- **Timeline (3 Weeks):**
  - *Week 1 (`Nov 30 – Dec 06, 2026`):* Repo setup, Storage/IAM deployment in `us-east-1`, JSON Schema contract lock, Fixtures & Glue/Athena.
  - *Week 2 (`Dec 07 – Dec 13, 2026`):* Rule Engine, Bedrock Advisor, Step Functions, SNS, and Unit/Security Tests.
  - *Week 3 (`Dec 14 – Dec 20, 2026`):* End-to-end AWS deployment, 6 Demo scenarios, Proposal/Workshop finalization, 3 Blogs, and FCAJ Submission / Portal handoff.

## 6. Cost Estimation (AWS Pricing Calculator) & Optimization

Operating costs are modeled using [AWS Pricing Calculator (`us-east-1`)](https://calculator.aws/#/estimate?id=01a72a395b70f2b5198ba5046a89a0dafbb3db3b) for an MVP workload (~100 scans/month):

| AWS Service | Estimated MVP Usage (Monthly) | Estimated Cost (USD/mo) | Optimization Measure |
| :--- | :--- | :---: | :--- |
| **Amazon S3 (4 buckets)** | `10 GB` Standard + `1,000` PUT/LIST + `5,000` GET | $0.24 | 30-day expiration on Inventory & Query Results |
| **Amazon Athena** | `100` queries × `10 MB` Parquet (`1 GB` scanned/mo) | $0.00 | Parquet format + selective `WHERE` filters |
| **AWS Lambda** | `1,000` requests, `256 MB`, `2,000 ms` (x86) | $0.00 | Covered by AWS Free Tier (1M requests/mo) |
| **AWS Step Functions** | `100` Standard Workflows × `12` transitions (`1,200` total) | $0.00 | Covered by AWS Free Tier (4,000 transitions/mo) |
| **Amazon Bedrock** | Amazon Nova reference model (`~1,000` input + `500` output tokens/req)* | $0.32 | Summarized JSON payload only (no raw CSV); `temperature=0.0` |
| **Amazon SNS** | `100` Email/Email-JSON notifications | $0.00 | First 1,000 SNS email notifications free/mo |
| **Total Advisor Operating Cost** | **Upfront: $0.00 — 12 Months: $6.72** | **$0.56 / month** | *Negligible overhead compared to S3 storage savings across TB-scale buckets* |

*\*Note: As `Ergo-1.0` was not separately listed in the AWS Pricing Calculator UI at estimate time, an equivalent Amazon Nova text model was used as the token-cost reference.*

## 7. Risks & Mitigation

| Risk | Severity | Mitigation Strategy |
| :--- | :---: | :--- |
| **Unsafe AI recommendation / accidental deletion** | High | IAM strictly forbids `DeleteObject` and `PutBucketLifecycleConfiguration`; deterministic Rule Engine gates all candidates; Human Approval required. |
| **Prompt injection in object keys / tags** | High | System prompt separated from `UNTRUSTED EVIDENCE`; strict JSON Schema (`additionalProperties: false`); invalid outputs route to `NEEDS_REVIEW`. |
| **Stale Inventory data (`STALE`)** | Medium | Enforce `inventory_age_hours <= 48`; stale runs route to `ReportStale` without proposing transitions. |
| **Overwriting or conflicting Lifecycle Rules** | Medium | Read existing rules, detect ID collisions and day-threshold conflicts (`LIFECYCLE_CONFLICT`), and output merge diffs only. |
| **S3 Inventory / SCA initial delay** | Low | Use Parquet/CSV `fixtures/` behind the same Athena/Glue interface for immediate testing and demo. |
