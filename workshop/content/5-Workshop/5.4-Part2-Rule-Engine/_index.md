---
title: "Part 2 - Rule Engine & Lifecycle Policy Gate"
date: 2026-12-15
weight: 4
chapter: false
pre: " <b> 5.4. </b> "
---

In this section, you will package, deploy, and verify the **deterministic Rule Engine and Lifecycle Policy Gate**—two AWS Lambda functions (`normalize-evidence` and `evaluate-rules`) that validate upstream metadata from Amazon Athena, enforce S3 storage-class safety boundaries, and safely merge proposed Lifecycle rules without overwriting existing ones.

{{% notice warning %}}
This component is strictly **read-only** on the source S3 bucket. It never calls `s3:DeleteObject` or `s3:PutBucketLifecycleConfiguration` automatically—all risky transitions or retention changes require human approval.
{{% /notice %}}

#### Architecture Overview

```text
Athena Results + Lifecycle Rules + Freshness (from Part 1)
        │
        ▼
[ Lambda: normalize-evidence ]  ──► Validates schemas/evidence-bundle.json
        │                            & redacts sensitive / prompt-injection text
        ▼
[ Lambda: evaluate-rules ]
   ├── Bucket Governance Checks  (Missing Lifecycle, Abort Multipart, Noncurrent Versions)
   ├── Object Lock / Legal Hold  (HIGH risk → ESCALATE for owner review)
   ├── Storage Class Policy      (128 KiB boundary, Age vs. Access Evidence, 30/90/180d)
   └── Lifecycle Merge & Diff    (Duplicate ID, Transition conflict, Unified Diff)
        │
        ▼
Bedrock Advisor & Step Functions PolicyGate (Part 3)
```

---

#### Step 1: Package the Lambda Deployment Bundle

Both Lambda functions use pure-Python standard libraries (with an automatic schema validation fallback in `normalize_evidence.py` when deployed without external C/Rust dependencies). Package `src/lifecycle_advisor` and `schemas/` into a clean ZIP archive using POSIX (`/`) paths for AWS Lambda Linux:

```powershell
python -c "import zipfile, pathlib; z=zipfile.ZipFile('rule-engine-lambda.zip','w',zipfile.ZIP_DEFLATED); [z.write(p, p.relative_to('src').as_posix()) for p in pathlib.Path('src/lifecycle_advisor').rglob('*.py')]; [z.write(p, p.as_posix()) for p in pathlib.Path('schemas').rglob('*.json')]; z.close(); print('ZIP OK')"
```

{{% notice note %}}
Using Python's `zipfile` with `.as_posix()` avoids Windows backslash (`\`) path issues inside ZIP entries when deploying to Linux-based AWS Lambda runtimes.
{{% /notice %}}

---

#### Step 2: Deploy and Test `normalize-evidence` on AWS Lambda

1. Open the [AWS Lambda Console](https://us-east-1.console.aws.amazon.com/lambda/home?region=us-east-1#/functions) in **us-east-1**.
2. Click **Create function** (**Create Event Function**):
   + Choose **Author from scratch**.
   + **Function name:** `normalize-evidence`
   + **Runtime source:** `AWS-managed runtimes` → **Runtime:** `Python 3.12`
   + **Architecture:** `x86_64`
   + **Permissions:** Expand execution role options, select **Use an existing role**, and choose `S3DataLifecycleAdvisorLifecycleReader`.
   + Click **Create Event Function**.

![Create normalize-evidence function](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-normalize-created.jpg)

3. Under the **Code** tab, click **Upload from** → **.zip file**, and upload `rule-engine-lambda.zip`.
4. Under **Runtime settings**, click **Edit**, set **Handler** to:
   `lifecycle_advisor.handlers.normalize_evidence.handler`
   and click **Save settings**.
5. Switch to the **Test** tab, select **Create new event**, name it `ValidAthenaInput`, paste the JSON below, and click **Test**:

```json
{
  "scan_id": "SCAN-DEMO-001",
  "bucket": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_generated_at": "2026-12-14T00:00:00Z",
  "freshness": { "status": "FRESH", "age_hours": 6.0, "max_allowed_hours": 48 },
  "versioning_enabled": true,
  "noncurrent_version_count": 0,
  "multipart_uploads_pending": 0,
  "lifecycle_rules": [
    {
      "ID": "abort-multipart",
      "Status": "Enabled",
      "Filter": {},
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
    }
  ],
  "athena_results": [
    {
      "prefix": "reports/monthly/",
      "object_count": 1200,
      "total_bytes": 500000000,
      "min_size": 262144,
      "current_storage_class": "STANDARD",
      "oldest_last_modified": "2026-06-01T00:00:00Z",
      "access_requests": 4,
      "retrieved_bytes": 2048000,
      "has_object_lock": false,
      "has_legal_hold": false
    }
  ]
}
```

6. Verify **Executing function: succeeded** and confirm the returned `object_groups` payload matches `schemas/evidence-bundle.json`.

![normalize-evidence Test Succeeded](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-normalize-test-ok.png)

---

#### Step 3: Deploy and Test `evaluate-rules` on AWS Lambda

1. Return to **Event Functions** in the [AWS Lambda Console](https://us-east-1.console.aws.amazon.com/lambda/home?region=us-east-1#/functions) and click **Create function**:
   + **Function name:** `evaluate-rules`
   + **Runtime:** `Python 3.12`
   + **Architecture:** `x86_64`
   + **Execution role:** **Use an existing role** → `S3DataLifecycleAdvisorLifecycleReader`.
   + Click **Create Event Function**.

![Create evaluate-rules function](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-evaluate-create.jpg)

2. Under the **Code** tab, upload the same `rule-engine-lambda.zip`.
3. Under **Runtime settings** → **Edit**, set **Handler** to:
   `lifecycle_advisor.handlers.evaluate_rules.handler`
   and click **Save settings**.
4. Open the **Test** tab, create a new event `EvaluateStandardIA` using the normalized payload below (with `object_groups`), and click **Test**:

```json
{
  "scan_id": "SCAN-DEMO-001",
  "bucket": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_generated_at": "2026-12-14T00:00:00Z",
  "freshness": { "status": "FRESH", "age_hours": 6.0, "max_allowed_hours": 48 },
  "versioning_enabled": true,
  "noncurrent_version_count": 0,
  "multipart_uploads_pending": 0,
  "lifecycle_rules": [
    {
      "ID": "abort-multipart",
      "Status": "Enabled",
      "Filter": {},
      "AbortIncompleteMultipartUpload": { "DaysAfterInitiation": 7 }
    }
  ],
  "object_groups": [
    {
      "bucket": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
      "prefix": "reports/monthly/",
      "object_count": 1200,
      "total_bytes": 500000000,
      "min_size": 262144,
      "current_storage_class": "STANDARD",
      "oldest_last_modified": "2026-06-01T00:00:00Z",
      "access_requests": 4,
      "retrieved_bytes": 2048000,
      "has_object_lock": false,
      "has_legal_hold": false
    }
  ]
}
```

{{% notice tip %}}
Verify that **Executing function: succeeded** returns `"decision": "RECOMMEND"`, a `STANDARD_TO_IA` recommendation for `reports/monthly/`, and `lifecycle_merge.diff` appending the new rule while preserving `abort-multipart`.
{{% /notice %}}

![evaluate-rules Test Succeeded](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-evaluate-test-ok.jpg)

---

#### Step 4: Verify All Safety Edge Cases via Unit Tests

Run the local `unittest` suite to validate all 13 deterministic boundaries—including objects `< 128 KiB`, missing access evidence, Object Lock escalation, stale inventory, prompt-injection redaction, and lifecycle rule conflicts:

```powershell
python -m unittest discover -s tests\unit -v
```

Confirm all **13 tests** pass (`Ran 13 tests ... OK`).
