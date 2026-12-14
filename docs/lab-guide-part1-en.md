# Lab Guide — Part 1: Configuring S3 Inventory / Storage Class Analysis, AWS Glue Data Catalog & Amazon Athena Queries

> **Critical Data Principle:**
> - **S3 Inventory** provides **object metadata only** (`size`, `last_modified_date`, `storage_class`, `version_id`, `is_latest`, `is_delete_marker`, `object_lock_mode`, `object_lock_legal_hold_status`). **S3 Inventory is NOT access frequency data**, and `LastModifiedDate` **does NOT equal** `LastAccessed`.
> - **S3 Storage Class Analysis (SCA)** is the separate source of **access evidence** (`retrieval_requests` and `retrieved_bytes` per prefix/tag and age bucket).

## Table of Contents

1. [Prerequisites & Environment Inputs](#1-prerequisites--environment-inputs)
2. [Step 1: Generate & Upload Demo Objects and Fixtures to S3](#2-step-1-generate--upload-demo-objects-and-fixtures-to-s3)
3. [Step 2: Deploy AWS Glue Data Catalog, Athena Workgroup & 4 Input Lambdas](#3-step-2-deploy-aws-glue-data-catalog-athena-workgroup--4-input-lambdas)
4. [Step 3: Execute the 5 SQL Queries in Amazon Athena Console](#4-step-3-execute-the-5-sql-queries-in-amazon-athena-console)
5. [Step 4: Validate the 4 Input Lambda Functions](#5-step-4-validate-the-4-input-lambda-functions)
6. [AWS Console Screenshot Checklist](#6-aws-console-screenshot-checklist)

---

## 1. Prerequisites & Environment Inputs

`StorageStack` and `IamStack` are deployed in `us-east-1`:

| Parameter | Team Environment Value (`us-east-1`) |
| :--- | :--- |
| `SourceBucketName` | `storagestack-sourcebucketddd2130a-jwlvtkenmno2` |
| `InventoryBucketName` | `storagestack-inventorybucketa869b8cb-avjp9csg1wtb` |
| `QueryResultsBucketName` | `storagestack-queryresultsbucketa33a3e24-erkccdblo22b` |
| `InventoryAnalyticsReaderRoleArn` | `arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorInventoryAnalyticsReader` |
| `LifecycleReaderRoleArn` | `arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorLifecycleReader` |

---

## 2. Step 1: Generate & Upload Demo Objects and Fixtures to S3

Because production S3 Inventory takes up to 48 hours for the first report and Storage Class Analysis observes access patterns over 30 days, we provide deterministic `fixtures/` covering all 4 evaluation scenarios:
1. Eligible `STANDARD` objects `>= 128 KiB` (`131072 bytes`) older than 30 days (`reports/old/report-001.parquet`, `report-002.parquet`).
2. Small objects `< 128 KiB` (`small/config.json` 4 KiB, `tmp/test-001.json` 2 KiB) — must NOT be recommended for `STANDARD_IA`.
3. Objects protected by **Object Lock `COMPLIANCE`** / **Legal Hold `ON`** (`archive/compliance.zip`, `archive/legal.zip`) — must escalate for human review.
4. Keys accumulating **> 5 noncurrent versions** (`logs/old/app.log` with 7 noncurrent versions).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r infrastructure\requirements.txt pyarrow pytest

# Build Athena-compatible Parquet fixture
python scripts\generate_fixtures.py

# Upload demo objects to SourceBucket and fixtures to InventoryBucket
python scripts\upload_demo_data.py `
  --region us-east-1 `
  --source-bucket storagestack-sourcebucketddd2130a-jwlvtkenmno2 `
  --inventory-bucket storagestack-inventorybucketa869b8cb-avjp9csg1wtb
```

> **Best Practice:** Keep CSV, Parquet, and Storage Class Analysis fixtures under separate prefixes (`fixtures/inventory-csv/`, `fixtures/inventory-parquet/`, `fixtures/storage-class-analysis/`) so Athena SerDes never read mismatched file formats under the same table location.

![S3 Demo Objects and Fixtures](./images/part1-s3-buckets-fixtures.png)
*Figure 1: Demo objects with versioning on `SourceBucket` and separated fixture prefixes on `InventoryBucket`.*

---

## 3. Step 2: Deploy AWS Glue Data Catalog, Athena Workgroup & 4 Input Lambdas

Deploy `AnalyticsStack` independently via AWS CDK (reusing the least-privilege IAM Roles created by `IamStack`):

```powershell
cdk deploy AnalyticsStack --region us-east-1
```

Resources provisioned:
- **Glue Database:** `s3_lifecycle_advisor`
- **Glue External Tables:** `object_inventory_csv`, `object_inventory_parquet`, `storage_class_analysis_csv`
- **Athena Workgroup:** `s3-lifecycle-advisor-workgroup` (`EnforceWorkGroupConfiguration=true`, `SSE_S3` encryption, output to `s3://storagestack-queryresultsbucketa33a3e24-erkccdblo22b/athena-results/`)
- **4 Input Lambdas:** `validate-input`, `check-freshness`, `read-lifecycle-config`, `run-athena-queries`

![Glue Data Catalog Tables](./images/part1-glue-catalog-tables.png)
*Figure 2: `s3_lifecycle_advisor` database and 3 External Tables in AWS Glue Console.*

---

## 4. Step 3: Execute the 5 SQL Queries in Amazon Athena Console

1. Open **Amazon Athena Console** in `us-east-1`.
2. Switch to Workgroup **`s3-lifecycle-advisor-workgroup`** and Database **`s3_lifecycle_advisor`**.
3. Run the SQL files in `sql/` (explicit columns only — never `SELECT *`):
   - `sql/create_inventory_table.sql` (DDL reference)
   - `sql/storage_by_class.sql` (object count & GiB by `storage_class`)
   - `sql/old_objects.sql` (`is_latest=true`, `is_delete_marker=false`, `storage_class='STANDARD'`, `size >= 131072`, `last_modified_date < current_timestamp - interval '30' day`)
   - `sql/noncurrent_versions.sql` (keys with > 5 noncurrent versions)
   - `sql/access_summary.sql` (combines SCA `retrieval_requests` / `retrieved_bytes` with Inventory Object Lock / Legal Hold / small-object counts per prefix; leaves `total_retrieval_requests` as `NULL` when SCA evidence is absent)

![Athena Query Results](./images/part1-athena-query-results.png)
*Figure 3: Successful Athena query output in `s3-lifecycle-advisor-workgroup`.*

---

## 5. Step 4: Validate the 4 Input Lambda Functions

```powershell
# Run local unit tests
python -m pytest tests\unit\test_tv2_data_analytics.py -v

# Invoke CheckFreshness with a STALE timestamp (> 48h)
aws lambda invoke `
  --region us-east-1 `
  --function-name s3-lifecycle-advisor-check-freshness `
  --payload '{"scan_id":"demo-stale","bucket_name":"storagestack-sourcebucketddd2130a-jwlvtkenmno2","inventory_timestamp":"2026-01-01T00:00:00Z"}' `
  --cli-binary-format raw-in-base64-out `
  out-freshness.json

# Invoke ReadLifecycleConfig on a bucket without lifecycle rules (safely returns [])
aws lambda invoke `
  --region us-east-1 `
  --function-name s3-lifecycle-advisor-read-lifecycle-config `
  --payload '{"scan_id":"demo-lc","bucket_name":"storagestack-sourcebucketddd2130a-jwlvtkenmno2"}' `
  --cli-binary-format raw-in-base64-out `
  out-lifecycle.json
```

---

## 6. AWS Console Screenshot Checklist

- [x] `part1-s3-buckets-fixtures.png`: S3 Console showing separated fixture prefixes in `InventoryBucket`.
- [x] `part1-s3-source-bucket.png`: S3 Console showing demo objects (`archive/`, `logs/`, `reports/`, `tmp/`) in `SourceBucket`.
- [x] `part1-glue-catalog-tables.png`: AWS Glue Console showing `s3_lifecycle_advisor` and its 3 tables.
- [x] `part1-athena-workgroup.png`: Athena Workgroup `s3-lifecycle-advisor-workgroup` configuration (`SSE_S3` + Output Location).
- [x] `part1-athena-query-results.png`: Athena query results in `s3-lifecycle-advisor-workgroup` (`Completed`, 3 storage classes).
- [x] `part1-lambda-tests.png`: AWS Lambda Console showing all 4 deployed Python 3.12 input functions.
