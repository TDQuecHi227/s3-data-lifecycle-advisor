# Lab Guide — Phần 1: Cấu hình S3 Inventory / Storage Class Analysis, AWS Glue Data Catalog & Truy vấn Amazon Athena

> **Lưu ý quan trọng về dữ liệu:**
> - **S3 Inventory** chỉ cung cấp **metadata của object** (`size`, `last_modified_date`, `storage_class`, `version_id`, `is_latest`, `is_delete_marker`, `object_lock_mode`, `object_lock_legal_hold_status`). **S3 Inventory KHÔNG phải là dữ liệu tần suất truy cập** và `LastModifiedDate` **KHÔNG đồng nghĩa với** `LastAccessed`.
> - **S3 Storage Class Analysis (SCA)** mới là nguồn **access evidence** (số lượng `retrieval_requests`, `retrieved_bytes` theo prefix/tag và nhóm tuổi object).

## Mục lục

1. [Điều kiện tiên quyết & Tài nguyên đầu vào](#1-điều-kiện-tiên-quyết--tài-nguyên-đầu-vào)
2. [Bước 1: Tạo & Upload dữ liệu demo + Fixtures lên S3](#2-bước-1-tạo--upload-dữ-liệu-demo--fixtures-lên-s3)
3. [Bước 2: Triển khai AWS Glue Data Catalog, Athena Workgroup & 4 Lambda đầu vào](#3-bước-2-triển-khai-aws-glue-data-catalog-athena-workgroup--4-lambda-đầu-vào)
4. [Bước 3: Chạy 5 truy vấn SQL trên Amazon Athena Console](#4-bước-3-chạy-5-truy-vấn-sql-trên-amazon-athena-console)
5. [Bước 4: Kiểm thử 4 Lambda đầu vào](#5-bước-4-kiểm-thử-4-lambda-đầu-vào)
6. [Danh sách ảnh chụp AWS Console cần bàn giao](#6-danh-sách-ảnh-chụp-aws-console-cần-bàn-giao)

---

## 1. Điều kiện tiên quyết & Tài nguyên đầu vào

Hạ tầng `StorageStack` và `IamStack` đã được triển khai tại region `us-east-1`:

| Tham số | Giá trị môi trường nhóm (`us-east-1`) |
| :--- | :--- |
| `SourceBucketName` | `storagestack-sourcebucketddd2130a-jwlvtkenmno2` |
| `InventoryBucketName` | `storagestack-inventorybucketa869b8cb-avjp9csg1wtb` |
| `QueryResultsBucketName` | `storagestack-queryresultsbucketa33a3e24-erkccdblo22b` |
| `InventoryAnalyticsReaderRoleArn` | `arn:aws:iam::<ACCOUNT_ID>:role/S3DataLifecycleAdvisorInventoryAnalyticsReader` |
| `LifecycleReaderRoleArn` | `arn:aws:iam::<ACCOUNT_ID>:role/S3DataLifecycleAdvisorLifecycleReader` |

---

## 2. Bước 1: Tạo & Upload dữ liệu demo + Fixtures lên S3

Vì S3 Inventory thật cần tới 48 giờ cho lần xuất đầu tiên và Storage Class Analysis cần 24–48 giờ (tối ưu sau 30 ngày quan sát), ta sử dụng bộ `fixtures/` chuẩn để kiểm thử ngay 4 kịch bản chấm điểm:
1. Object `>= 128 KiB` (`131072 bytes`), `STANDARD`, tuổi > 30 ngày (`reports/old/report-001.parquet`, `report-002.parquet`).
2. Object nhỏ `< 128 KiB` (`small/config.json` 4 KiB, `tmp/test-001.json` 2 KiB) — tránh đề xuất `STANDARD_IA` gây lỗ phí chuyển đổi.
3. Object có **Object Lock `COMPLIANCE`** / **Legal Hold `ON`** (`archive/compliance.zip`, `archive/legal.zip`) — bắt buộc escalate.
4. Key có nhiều **noncurrent versions** (> 5 versions: `logs/old/app.log` có 7 noncurrent versions).

### 2.1. Sinh file `fixtures/inventory.parquet` và upload lên S3

```powershell
# Từ thư mục gốc repository s3-data-lifecycle-advisor
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r infrastructure\requirements.txt pyarrow pytest

# Sinh file Parquet chuẩn schema S3 Inventory (tương thích Athena)
python scripts\generate_fixtures.py

# Upload demo objects lên SourceBucket và fixtures lên InventoryBucket
python scripts\upload_demo_data.py `
  --region us-east-1 `
  --source-bucket storagestack-sourcebucketddd2130a-jwlvtkenmno2 `
  --inventory-bucket storagestack-inventorybucketa869b8cb-avjp9csg1wtb
```

> **Lưu ý kiến trúc:** Mỗi bảng External Table trong AWS Glue/Athena phải trỏ tới một prefix riêng biệt (`fixtures/inventory-csv/`, `fixtures/inventory-parquet/`, `fixtures/storage-class-analysis/`) để tránh lỗi SerDe khi trộn file CSV và Parquet chung một thư mục.

![S3 Demo Objects và Fixtures](./images/part1-s3-buckets-fixtures.png)
*Hình 1: Các object mẫu trên `SourceBucket` (có nhiều version cho `logs/old/app.log`) và bộ `fixtures/` phân tách prefix trên `InventoryBucket`.*

---

## 3. Bước 2: Triển khai AWS Glue Data Catalog, Athena Workgroup & 4 Lambda đầu vào

Triển khai `AnalyticsStack` bằng AWS CDK (sử dụng lại đúng 2 IAM Role least-privilege của `IamStack`, không chỉnh sửa `StorageStack` hay `IamStack`):

```powershell
cdk deploy AnalyticsStack --region us-east-1
```

Stack sẽ tạo:
- **Glue Database:** `s3_lifecycle_advisor`
- **Glue External Tables:** `object_inventory_csv`, `object_inventory_parquet`, `storage_class_analysis_csv`
- **Athena Workgroup:** `s3-lifecycle-advisor-workgroup` (bật `EnforceWorkGroupConfiguration`, mã hóa kết quả `SSE_S3`, output tại `s3://storagestack-queryresultsbucketa33a3e24-erkccdblo22b/athena-results/`)
- **4 Lambda đầu vào:**
  - `s3-lifecycle-advisor-validate-input`
  - `s3-lifecycle-advisor-check-freshness`
  - `s3-lifecycle-advisor-read-lifecycle-config`
  - `s3-lifecycle-advisor-run-athena-queries`

![Glue Data Catalog Tables](./images/part1-glue-catalog-tables.png)
*Hình 2: Database `s3_lifecycle_advisor` cùng 3 bảng External Table trên AWS Glue Console.*

---

## 4. Bước 3: Chạy 5 truy vấn SQL trên Amazon Athena Console

1. Mở **Amazon Athena Console** tại region `us-east-1`.
2. Chọn Workgroup **`s3-lifecycle-advisor-workgroup`** và Database **`s3_lifecycle_advisor`**.
3. Chạy lần lượt các truy vấn trong thư mục `sql/` (tuyệt đối không dùng `SELECT *`):

### 4.1. Tổng hợp dung lượng theo Storage Class (`sql/storage_by_class.sql`)

```sql
SELECT
    storage_class,
    COUNT(1) AS object_count,
    COALESCE(SUM(size), 0) AS total_bytes,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS total_gib
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = true
  AND is_delete_marker = false
GROUP BY storage_class
ORDER BY total_bytes DESC;
```

### 4.2. Lọc ứng viên object cũ & đủ ngưỡng >= 128 KiB (`sql/old_objects.sql`)

```sql
SELECT
    CASE WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/')) ELSE '' END AS prefix,
    key,
    size,
    ROUND(size / 1048576.0, 4) AS size_mib,
    last_modified_date,
    date_diff('day', last_modified_date, current_timestamp) AS age_days,
    storage_class,
    COALESCE(object_lock_mode, '') AS object_lock_mode,
    COALESCE(object_lock_legal_hold_status, 'OFF') AS object_lock_legal_hold_status
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = true
  AND is_delete_marker = false
  AND storage_class = 'STANDARD'
  AND size >= 131072
  AND last_modified_date < current_timestamp - interval '30' day
ORDER BY size DESC, last_modified_date ASC;
```

### 4.3. Phát hiện key tích lũy nhiều noncurrent versions (`sql/noncurrent_versions.sql`)

```sql
SELECT
    CASE WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/')) ELSE '' END AS prefix,
    key,
    COUNT(1) AS noncurrent_version_count,
    COALESCE(SUM(size), 0) AS noncurrent_total_bytes,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS noncurrent_total_gib,
    MIN(last_modified_date) AS oldest_noncurrent_date,
    MAX(last_modified_date) AS newest_noncurrent_date
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = false
  AND is_delete_marker = false
GROUP BY
    CASE WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/')) ELSE '' END,
    key
HAVING COUNT(1) > 5
ORDER BY noncurrent_version_count DESC, noncurrent_total_bytes DESC;
```

### 4.4. Tổng hợp Access Evidence (SCA) & Object Lock (`sql/access_summary.sql`)

Chạy nguyên văn file `sql/access_summary.sql` để kết hợp `retrieval_requests` / `retrieved_bytes` từ bảng `storage_class_analysis_csv` với số lượng object nhỏ (`< 128 KiB`), Object Lock và Legal Hold theo từng prefix. Prefix nào chưa có dữ liệu SCA sẽ giữ `total_retrieval_requests = NULL` và `has_access_evidence = false` để Rule Engine trả về `NEEDS_EVIDENCE`.

![Athena Query Results](./images/part1-athena-query-results.png)
*Hình 3: Kết quả chạy truy vấn trên Amazon Athena Console với Workgroup `s3-lifecycle-advisor-workgroup`.*

---

## 5. Bước 4: Kiểm thử 4 Lambda đầu vào

### Chạy Unit Test cục bộ

```powershell
python -m pytest tests\unit\test_tv2_data_analytics.py -v
```

### Test nhanh trên AWS CLI (ví dụ kịch bản STALE & NoSuchLifecycleConfiguration)

```powershell
aws lambda invoke `
  --region us-east-1 `
  --function-name s3-lifecycle-advisor-check-freshness `
  --payload '{"scan_id":"demo-stale","bucket_name":"storagestack-sourcebucketddd2130a-jwlvtkenmno2","inventory_timestamp":"2026-01-01T00:00:00Z"}' `
  --cli-binary-format raw-in-base64-out `
  out-freshness.json

aws lambda invoke `
  --region us-east-1 `
  --function-name s3-lifecycle-advisor-read-lifecycle-config `
  --payload '{"scan_id":"demo-lc","bucket_name":"storagestack-sourcebucketddd2130a-jwlvtkenmno2"}' `
  --cli-binary-format raw-in-base64-out `
  out-lifecycle.json
```

---

## 6. Danh sách ảnh chụp AWS Console cần bàn giao

- [x] `part1-s3-buckets-fixtures.png`: S3 Console hiển thị bộ `fixtures/` tách prefix trên `InventoryBucket`.
- [x] `part1-s3-source-bucket.png`: S3 Console hiển thị demo objects (`archive/`, `logs/`, `reports/`, `tmp/`) trên `SourceBucket`.
- [x] `part1-glue-catalog-tables.png`: AWS Glue Console hiển thị database `s3_lifecycle_advisor` và 3 bảng External Tables.
- [x] `part1-athena-workgroup.png`: Amazon Athena Workgroup `s3-lifecycle-advisor-workgroup` với Output Location & mã hóa `SSE_S3`.
- [x] `part1-athena-query-results.png`: Kết quả chạy thành công truy vấn trên Amazon Athena Console (`Completed`, 3 storage classes).
- [x] `part1-lambda-tests.png`: AWS Lambda Console hiển thị đủ 4 Lambda đầu vào (`validate-input`, `check-freshness`, `read-lifecycle-config`, `run-athena-queries`).
