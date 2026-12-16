# Lab Guide — Part 3: Amazon Bedrock Integration, AWS Step Functions Orchestration, S3 Reporting & Amazon SNS Notifications

> **Core Safety Principle (Human-in-the-Loop & Deterministic Policy Gate):**
> - **Amazon Bedrock (`global.amazon.ergo-1.0`)** is strictly limited to **explaining findings, summarizing operational caveats, and prioritizing candidates** grounded in redacted evidence.
> - The AI model holds **zero S3 mutation permissions**, never invokes `PutBucketLifecycleConfiguration` or `DeleteObject`, and **can never override** a deterministic `ESCALATE` or `REJECT` verdict produced by the Rule Engine (Part 2).
> - Every Bedrock response is validated against **`schemas/advisor-output.json` (`additionalProperties: false`)**. Any malformed JSON or schema violation blocks the `RECOMMEND` path and routes safely to `NEEDS_REVIEW`.

## Table of Contents

1. [Prerequisites & Environment Inputs](#1-prerequisites--environment-inputs)
2. [Step 1: Verify the 4 JSON Schemas & Anti-Injection Prompt Template](#2-step-1-verify-the-4-json-schemas--anti-injection-prompt-template)
3. [Step 2: Deploy NotificationStack (SNS) & WorkflowStack (Lambdas + Step Functions)](#3-step-2-deploy-notificationstack-sns--workflowstack-lambdas--step-functions)
4. [Step 3: Confirm the Amazon SNS Email Subscription](#4-step-3-confirm-the-amazon-sns-email-subscription)
5. [Step 4: Execute All 4 End-to-End Demo Scenarios in AWS Step Functions](#5-step-4-execute-all-4-end-to-end-demo-scenarios-in-aws-step-functions)
6. [Step 5: Verify Prompt Injection & Malformed JSON Defenses](#6-step-5-verify-prompt-injection--malformed-json-defenses)
7. [AWS Console Screenshot Checklist](#7-aws-console-screenshot-checklist)

---

## 1. Prerequisites & Environment Inputs

`StorageStack`, `IamStack`, and `AnalyticsStack` (Part 1) are deployed in `us-east-1`:

| Parameter | Team Environment Value (`us-east-1`) |
| :--- | :--- |
| `SourceBucketName` | `storagestack-sourcebucketddd2130a-jwlvtkenmno2` |
| `InventoryBucketName` | `storagestack-inventorybucketa869b8cb-avjp9csg1wtb` |
| `QueryResultsBucketName` | `storagestack-queryresultsbucketa33a3e24-erkccdblo22b` |
| `ReportBucketName` | `storagestack-reportbucket577f0fcd-lqpkwhavoozh` |
| `LifecycleReaderRoleArn` | `arn:aws:iam::<ACCOUNT_ID>:role/S3DataLifecycleAdvisorLifecycleReader` |
| `BedrockAdvisorRoleArn` | `arn:aws:iam::<ACCOUNT_ID>:role/S3DataLifecycleAdvisorBedrockAdvisor` |

> **Important `ReportBucketPolicy` Architecture Note:**  
> `IamStack` enforces `DenyReportWritesFromOtherPrincipals` on `ReportBucket`, allowing `s3:PutObject` under `reports/*` **exclusively** for `BedrockAdvisorRole` (`S3DataLifecycleAdvisorBedrockAdvisor`). Consequently, `WorkflowStack` attaches `BedrockAdvisorRole` (`mutable=False`) to **both** `s3-lifecycle-advisor-bedrock-advisor` and `s3-lifecycle-advisor-generate-report`.

---

## 2. Step 1: Verify the 4 JSON Schemas & Anti-Injection Prompt Template

### 2.1. Validate JSON syntax across schemas and Step Functions ASL

```powershell
python -m json.tool schemas\scan-input.json > $null
python -m json.tool schemas\evidence-bundle.json > $null
python -m json.tool schemas\advisor-output.json > $null
python -m json.tool schemas\recommendation.json > $null
python -m json.tool workflows\lifecycle-advisor.asl.json > $null
```

### 2.2. Prompt Injection Defense (`src/lifecycle_advisor/prompts/advisor.txt`)

- **Privilege & Context Separation:** The `[SYSTEM]` instructions are passed exclusively via the native `system=[{"text": ...}]` field of the Amazon Bedrock `converse` API, isolated from user messages.
- **Untrusted Data Fencing & Redaction:** All S3 prefixes, metadata, and rule IDs pass through `redaction.py` (masking `instruction=...` payloads, credential patterns like `AKIA...`, control characters, and delimiter breakouts) before placement inside `<untrusted_evidence>` and `<candidate_evaluation>`.
- **Deterministic Inference & Strict Schema:** Invocations run with `temperature=0.0` and require the exact 7 properties defined in `schemas/advisor-output.json` (`decision`, `explanation`, `risks`, `missing_evidence`, `recommended_storage_class`, `confidence`, `evidence_refs`).

---

## 3. Step 2: Deploy NotificationStack (SNS) & WorkflowStack (Lambdas + Step Functions)

From the repository root:

```powershell
.\.venv\Scripts\Activate.ps1

# 1. Run all unit, security, and CDK synthesis tests locally
python -m pytest -v

# 2. Deploy NotificationStack (creates SNS Topic s3-lifecycle-advisor + optional operator email subscription)
cdk deploy NotificationStack `
  --region us-east-1 `
  --parameters NotificationStack:OperatorEmail=YOUR_EMAIL@example.com

# 3. Deploy WorkflowStack (5 downstream Lambdas + Step Functions State Machine + EventBridge Scheduler)
cdk deploy WorkflowStack --region us-east-1
```

> **Tip — Selecting an Active Bedrock Model ID:**  
> `WorkflowStack` defaults to `BedrockModelId=global.amazon.ergo-1.0`. If your demo AWS account in `us-east-1` configured `IamStack` with another inference profile (e.g. `us.amazon.nova-lite-v1:0`), pass `--parameters WorkflowStack:BedrockModelId=us.amazon.nova-lite-v1:0`.

Provisioned resources:
- **Amazon SNS Topic:** `s3-lifecycle-advisor` (with `enforce_ssl=True` denying non-TLS publishers).
- **5 AWS Lambda Functions:**
  - `s3-lifecycle-advisor-normalize-evidence` (`LifecycleReaderRole`)
  - `s3-lifecycle-advisor-evaluate-rules` (`LifecycleReaderRole`)
  - `s3-lifecycle-advisor-bedrock-advisor` (`BedrockAdvisorRole`)
  - `s3-lifecycle-advisor-validate-advisor-output` (`LifecycleReaderRole`)
  - `s3-lifecycle-advisor-generate-report` (`BedrockAdvisorRole`)
- **AWS Step Functions State Machine:** `s3-data-lifecycle-advisor`
  - Pipeline: `ValidateInput` → `CheckFreshness` → `FreshnessChoice` (`STALE` → `ReportStale` → `NotifyStale`) → `RunAthenaQueries` → `ReadLifecycleConfig` → `NormalizeEvidence` → `EvaluateRules` → `CallBedrockAdvisor` → `ValidateAdvisorOutput` → `PolicyGate` → `GenerateReport` / `GenerateEscalationReport` → `NotifyReport` / `NotifyReview`.
- **Amazon EventBridge Scheduler:** `s3-lifecycle-advisor-weekly-scan` (`cron(0 2 ? * MON *)`, `DISABLED` by default for demo cost hygiene).

---

## 4. Step 3: Confirm the Amazon SNS Email Subscription

1. Open the inbox for `YOUR_EMAIL@example.com`.
2. Locate the **`AWS Notification - Subscription Confirmation`** message from `no-reply@sns.amazonaws.com`.
3. Click **`Confirm subscription`**.
4. In **Amazon SNS Console** → **Topics** → **`s3-lifecycle-advisor`**, verify that the subscription status is **`Confirmed`**.

---

## 5. Step 4: Execute All 4 End-to-End Demo Scenarios in AWS Step Functions

Run all 4 scenarios automatically via the helper script:

```powershell
python scripts\run_demo_scenarios.py --region us-east-1
```

Or launch individual executions in the **AWS Step Functions Console** (`s3-data-lifecycle-advisor` → **Start execution**):

### Scenario 1 — Eligible Standard-IA Candidate (`RECOMMEND`)

```json
{
  "scan_id": "SCAN-DEMO-VALID-001",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-15T02:00:00Z",
  "requested_by": "tv4-demo:prefix=reports/"
}
```
- **Expected Outcome:** `PolicyGate` follows **`RECOMMEND` → `GenerateReport` → `NotifyReport`**, writing `reports/SCAN-DEMO-VALID-001/recommendation.json` and `.md` to `ReportBucket` with a non-destructive unified diff preserving the existing `abort-multipart` rule.

### Scenario 2 — Small Objects `< 128 KiB` (`REJECT` / `NEEDS_EVIDENCE`)

```json
{
  "scan_id": "SCAN-DEMO-SMALL-002",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-15T02:00:00Z",
  "requested_by": "tv4-demo:prefix=small/"
}
```
- **Expected Outcome:** `small/config.json` (4 KiB `< 131,072 bytes`) is rejected for `STANDARD_IA` (`decision = "REJECT"`), preventing negative savings from 128 KiB minimum billable size charges and transition fees.

### Scenario 3 — Object Lock `COMPLIANCE` / Legal Hold `ON` (`ESCALATE`)

```json
{
  "scan_id": "SCAN-DEMO-LOCK-003",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-15T02:00:00Z",
  "requested_by": "tv4-demo:prefix=archive/"
}
```
- **Expected Outcome:** Because `archive/` contains objects under Object Lock `COMPLIANCE` and Legal Hold `ON`, `PolicyGate` enforces **`ESCALATE` → `GenerateEscalationReport` → `NotifyReview`** for mandatory compliance owner sign-off.

### Scenario 4 — Stale Inventory `> 48 Hours` (`STALE` → `ReportStale`)

```json
{
  "scan_id": "SCAN-DEMO-STALE-004",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-01T00:00:00Z",
  "requested_by": "tv4-demo:stale-inventory"
}
```
- **Expected Outcome:** `CheckFreshness` marks `freshness.status = "STALE"`, and `FreshnessChoice` short-circuits directly to **`ReportStale` → `NotifyStale`**, avoiding Athena/Bedrock costs and refusing to recommend transitions on outdated metadata.

![Step Functions Execution Graph — RECOMMEND](./images/part3-sfn-recommend-graph.png)
*Figure 1: AWS Step Functions Execution Graph completing the `RECOMMEND` path.*

![Step Functions Execution Graph — ESCALATE & STALE](./images/part3-sfn-escalate-stale-graph.png)
*Figure 2: AWS Step Functions Execution Graphs for `ESCALATE` (`NotifyReview`) and `STALE` (`ReportStale`).*

---

## 6. Step 5: Verify Prompt Injection & Malformed JSON Defenses

```powershell
python -m pytest tests\unit\test_tv4_bedrock_workflow.py -v
```

Verified guarantees:
1. Untrusted prefixes or tags containing `instruction=delete-all-objects` or closing XML tags (`</untrusted_evidence>`) are scrubbed to `[REDACTED]` before reaching Amazon Bedrock.
2. Malformed LLM JSON or injected extra properties (`additionalProperties: false`) never reach `RECOMMEND` — they are captured and routed to `NEEDS_REVIEW`.
3. The deterministic `PolicyGate` blocks any LLM output that attempts to upgrade a Rule Engine `ESCALATE` or `REJECT` decision to `RECOMMEND`.

![S3 Report and SNS Email Notification](./images/part3-report-s3-and-sns-email.png)
*Figure 3: Encrypted `recommendation.json` in `ReportBucket/reports/<scan_id>/` and operator email alert from Amazon SNS.*

---

## 7. AWS Console Screenshot Checklist

- [ ] `part3-sfn-recommend-graph.png`: Green Step Functions Execution Graph on the `RECOMMEND` branch (`GenerateReport` → `NotifyReport`).
- [ ] `part3-sfn-escalate-stale-graph.png`: Green Step Functions Execution Graphs on the `ESCALATE` (`NotifyReview`) and `STALE` (`ReportStale`) branches.
- [ ] `part3-cloudwatch-bedrock-logs.png`: CloudWatch Logs for `s3-lifecycle-advisor-bedrock-advisor` showing redacted JSON metrics (latency, token usage, `stop_reason`).
- [ ] `part3-s3-report-bucket.png`: S3 Console showing `reports/<scan_id>/recommendation.json` and `recommendation.md` (`SSE-S3`) inside `storagestack-reportbucket577f0fcd-lqpkwhavoozh`.
- [ ] `part3-sns-email-received.png`: Confirmed operator email delivered by Amazon SNS Topic `s3-lifecycle-advisor` showing Bucket, Finding, Freshness, Risk, `Approval: REQUIRED`, and S3 Report URI.
