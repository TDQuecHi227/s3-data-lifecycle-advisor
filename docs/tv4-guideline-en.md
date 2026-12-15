# Deployment, Operations & Testing Guideline (TV4 Guideline — English)

> **Scope:** Complete technical and operational guideline for **Member 4 (AI & Workflow Engineer)** and operators of **S3 Data Lifecycle Advisor** — covering Amazon Bedrock integration, AWS Step Functions orchestration, S3 report persistence, Amazon SNS notifications, Windows/AWS troubleshooting, and team handoff deliverables.

---

## 1. Architecture & End-to-End Execution Flow (TV4)

Member 4 connects the analytics ingestion layer (Member 2 — AWS Glue & Amazon Athena) and the deterministic safety engine (Member 3 — Rule Engine & Lifecycle Merge) into an auditable **Human-in-the-Loop** workflow:

```text
Scan Input JSON (schemas/scan-input.json)
   │
   ▼
[1] ValidateInput ──► [2] CheckFreshness ──► FreshnessChoice
                                                ├── STALE (> 48h) ──► ReportStale ──► NotifyStale (SNS)
                                                └── FRESH (<= 48h)
                                                       │
                                                       ▼
                     [3] RunAthenaQueries ──► [4] ReadLifecycleConfig ──► [5] NormalizeEvidence
                                                                                 │
                                                                                 ▼
                     [8] PolicyGate ◄── [7] ValidateAdvisorOutput ◄── [6] CallBedrockAdvisor ◄── [5b] EvaluateRules
                          ├── RECOMMEND / REJECT ───────► GenerateReport ───────────► NotifyReport (SNS)
                          └── ESCALATE / NEEDS_REVIEW ──► GenerateEscalationReport ─► NotifyReview (SNS)
```

### AWS Resources Managed by TV4 (`us-east-1`)

| Component | AWS Resource Name | Attached IAM Role | Responsibility |
| :--- | :--- | :--- | :--- |
| **SNS Topic** | `s3-lifecycle-advisor` | Resource Policy (`enforce_ssl`) | Delivers operator recommendation & escalation emails |
| **Lambda #1** | `s3-lifecycle-advisor-normalize-evidence` | `S3DataLifecycleAdvisorLifecycleReader` | Normalizes Athena/S3 outputs into `evidence-bundle.json` and scrubs untrusted strings (`redaction`) |
| **Lambda #2** | `s3-lifecycle-advisor-evaluate-rules` | `S3DataLifecycleAdvisorLifecycleReader` | Executes deterministic Rule Engine and safe Lifecycle Merge/Diff |
| **Lambda #3** | `s3-lifecycle-advisor-bedrock-advisor` | `S3DataLifecycleAdvisorBedrockAdvisor` | Invokes Amazon Bedrock (`converse` API, `temperature=0.0`) to explain findings |
| **Lambda #4** | `s3-lifecycle-advisor-validate-advisor-output` | `S3DataLifecycleAdvisorLifecycleReader` | Enforces `advisor-output.json` (`additionalProperties: false`) & deterministic Policy Gate |
| **Lambda #5** | `s3-lifecycle-advisor-generate-report` | `S3DataLifecycleAdvisorBedrockAdvisor` | Persists `recommendation.json` & `recommendation.md` (`SSE-S3`) under `ReportBucket/reports/<scan_id>/` |
| **Step Functions** | `s3-data-lifecycle-advisor` | `LifecycleAdvisorStateMachineRole` | Orchestrates all states with bounded `Retry` and `Catch` blocks |
| **Scheduler** | `s3-lifecycle-advisor-weekly-scan` | `WeeklyScanSchedulerRole` | Optional weekly Monday scan trigger (`DISABLED` by default for demo cost control) |

> **Critical `ReportBucketPolicy` Constraint:**  
> `storagestack-reportbucket577f0fcd-lqpkwhavoozh` enforces `DenyReportWritesFromOtherPrincipals`, denying `s3:PutObject` for every principal except `S3DataLifecycleAdvisorBedrockAdvisor`. Therefore, **both** `bedrock_advisor` and `generate_report` share `BedrockAdvisorRole` (`mutable=False`).

---

## 2. TV4 Repository File Map

- `schemas/` (mirrored into `src/lifecycle_advisor/schemas/` for zero-Docker Lambda packaging):
  - `scan-input.json`: Validated input contract for triggering a scan.
  - `evidence-bundle.json`: Normalized, redacted evidence bundle passed to Rule Engine & Bedrock.
  - `advisor-output.json`: Strict 7-field JSON contract required from Amazon Bedrock.
  - `recommendation.json`: Final report schema persisted to `ReportBucket`.
- `src/lifecycle_advisor/prompts/advisor.txt`: Prompt template separating `[SYSTEM]` instructions from `<untrusted_evidence>`.
- `src/lifecycle_advisor/adapters/bedrock.py` & `sns.py`: Service wrappers for Bedrock Runtime (`converse`) and Amazon SNS.
- `src/lifecycle_advisor/handlers/`: `bedrock_advisor.py`, `validate_advisor_output.py`, `generate_report.py`, `normalize_evidence.py`.
- `src/lifecycle_advisor/reporting/report_renderer.py`: JSON report builder, Markdown renderer, and SNS message formatter.
- `workflows/lifecycle-advisor.asl.json`: Step Functions state machine definition in Amazon States Language (ASL).
- `infrastructure/notification_stack.py` & `workflow_stack.py`: AWS CDK infrastructure stacks (Python).
- `scripts/run_demo_scenarios.py`: Automated runner for all 4 end-to-end Step Functions demo scenarios.
- `tests/unit/test_tv4_bedrock_workflow.py`: Unit, prompt-injection security, schema-validation, and CDK synthesis tests.

---

## 3. Local Setup & Verification (Windows PowerShell)

> **Windows PowerShell Tip:**  
> If PowerShell blocks `.ps1` activation scripts (`running scripts is disabled on this system`), invoke `.\.venv\Scripts\python.exe` and `npx.cmd` directly as shown below.

```powershell
cd D:\s3-data-lifecycle-advisor

# 1. Create virtual environment (if needed) and install dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -r infrastructure\requirements.txt pyarrow

# 2. Validate JSON syntax across all schemas and Step Functions ASL
.\.venv\Scripts\python.exe -m json.tool schemas\scan-input.json > $null
.\.venv\Scripts\python.exe -m json.tool schemas\evidence-bundle.json > $null
.\.venv\Scripts\python.exe -m json.tool schemas\advisor-output.json > $null
.\.venv\Scripts\python.exe -m json.tool schemas\recommendation.json > $null
.\.venv\Scripts\python.exe -m json.tool workflows\lifecycle-advisor.asl.json > $null

# 3. Run the complete 41-test suite (TV2 + TV3 + TV4 + CDK synthesis)
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 4. Deploying to AWS (`us-east-1`) & Subscribing to Amazon SNS

### Step 4.1. Confirm AWS CLI Identity
```powershell
aws sts get-caller-identity --region us-east-1
```
Verify that `Account` equals `800380166436`.

### Step 4.2. Deploy `NotificationStack` and `WorkflowStack`
```powershell
$env:PATH = "$PWD\.venv\Scripts;$env:PATH"

# Deploy SNS Topic with operator email subscription (replace with your real email)
& "C:\Program Files\nodejs\npx.cmd" -y aws-cdk deploy NotificationStack `
  --region us-east-1 `
  --parameters NotificationStack:OperatorEmail=YOUR_EMAIL@gmail.com

# Deploy the 5 downstream Lambdas + Step Functions State Machine + EventBridge Scheduler
& "C:\Program Files\nodejs\npx.cmd" -y aws-cdk deploy WorkflowStack --region us-east-1
```

### Step 4.3. Confirm the SNS Subscription Email
Open `YOUR_EMAIL@gmail.com`, find the **`AWS Notification - Subscription Confirmation`** email from Amazon SNS, and click **`Confirm subscription`**.  
*(Alternatively, you can add an email subscriber anytime in the AWS Console under **Amazon SNS → Topics → `s3-lifecycle-advisor` → Create subscription → Protocol: Email**).*

---

## 5. Running All 4 End-to-End Demo Scenarios

Trigger all 4 evaluation scenarios automatically:

```powershell
.\.venv\Scripts\python.exe scripts\run_demo_scenarios.py --region us-east-1
```

| # | Demo Scenario | Scope / Key Input | Expected `PolicyGate` Path | Key Architectural Proof |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Valid Candidate** | `reports/` (`>= 128 KiB`, `> 30d`, `1` SCA request) | **`RECOMMEND`** (`STANDARD_IA`) | Combines age, size, and low access evidence; generates a non-destructive unified diff preserving the existing `abort-multipart` rule. |
| **2** | **Small Object** | `small/` (`4 KiB < 128 KiB`) | **`REJECT`** (`NEEDS_EVIDENCE`) | Blocks transitions below `131,072 bytes`, preventing losses from 128 KiB minimum billable charges and per-object transition fees. |
| **3** | **Object Lock / Legal Hold** | `archive/` (`COMPLIANCE`, Legal Hold `ON`) | **`ESCALATE`** (`NotifyReview`) | Flags compliance-locked objects as `HIGH` risk and escalates to human review without proposing expiration. |
| **4** | **Stale Inventory** | `inventory_timestamp` older than `48h` | **`STALE`** (`ReportStale`) | Short-circuits at `FreshnessChoice`, skipping Athena & Bedrock costs and refusing to act on stale metadata. |

---

## 6. Troubleshooting Guide

1. **`npx.ps1 cannot be loaded because running scripts is disabled on this system`:**
   - Call `& "C:\Program Files\nodejs\npx.cmd"` instead of `npx`.
2. **`AccessDenied` when writing `recommendation.json` to `ReportBucket`:**
   - Ensure `s3-lifecycle-advisor-generate-report` executes under `arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorBedrockAdvisor` (configured by default in `WorkflowStack`).
3. **Free-Tier / Student AWS Account Bedrock Restriction (`Error 002: Access to Bedrock models is not allowed for this account`):**
   - `WorkflowStack` includes built-in account-restriction resilience (`BEDROCK_FALLBACK_ON_ACCOUNT_BLOCK=true`): `bedrock-advisor` always attempts a live `bedrock-runtime:Converse` invocation (recorded in CloudWatch Logs), and if AWS returns account-level `Error 002`, it deterministically synthesizes a strict 7-field `advisor-output.json` response from verified Athena/S3 evidence so Step Functions, S3 report generation, and SNS emails succeed end-to-end. Once Bedrock model access is enabled on the AWS account, live `global.amazon.ergo-1.0` responses take effect automatically without code changes.
4. **No SNS Email Received:**
   - Check your **Spam / Promotions** folder and verify in **Amazon SNS Console → `s3-lifecycle-advisor`** that the subscription status is **`Confirmed`** rather than `PendingConfirmation`.

---

## 7. Final Handoff Checklist for Member 5 (Workshop Integrator)

- [x] Canonical 4 JSON Schemas in `schemas/` + 41 passing Unit/Security/CDK tests.
- [x] Bilingual Step-by-step Lab Guide Part 3: `docs/lab-guide-part3-vi.md` and `docs/lab-guide-part3-en.md`.
- [x] Bilingual Operational & Deployment Guidelines: `docs/tv4-guideline-vi.md` and `docs/tv4-guideline-en.md`.
- [ ] Deployed Step Functions State Machine ARN + sample `recommendation.json` S3 URI in `ReportBucket`.
- [ ] 5 AWS Console screenshots saved under `docs/images/`:
  1. `part3-sfn-recommend-graph.png`
  2. `part3-sfn-escalate-stale-graph.png`
  3. `part3-cloudwatch-bedrock-logs.png`
  4. `part3-s3-report-bucket.png`
  5. `part3-sns-email-received.png`
- [ ] Security Hygiene: **Rotate or deactivate any IAM Access Key** exposed in screenshots after completing your demo, and never commit credentials to Git.
