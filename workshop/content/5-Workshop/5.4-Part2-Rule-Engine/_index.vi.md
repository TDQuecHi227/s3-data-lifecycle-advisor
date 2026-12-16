---
title: "Phần 2 - Rule Engine & Lifecycle Policy Gate"
date: 2026-12-15
weight: 4
chapter: false
pre: " <b> 5.4. </b> "
---

Trong phần này, bạn sẽ đóng gói, triển khai và kiểm thử **Deterministic Rule Engine & Lifecycle Policy Gate** — gồm hai hàm AWS Lambda (`normalize-evidence` và `evaluate-rules`) dùng để chuẩn hóa dữ liệu từ Amazon Athena, áp dụng các quy tắc an toàn khi chuyển Storage Class và hợp nhất Lifecycle Rule mới mà không ghi đè cấu hình hiện có.

{{% notice warning %}}
Thành phần này chỉ hoạt động ở chế độ **chỉ đọc (read-only)** đối với source bucket. Hệ thống không bao giờ tự gọi `s3:DeleteObject` hay `s3:PutBucketLifecycleConfiguration` — mọi thay đổi có rủi ro đều phải chờ con người phê duyệt.
{{% /notice %}}

#### Tổng quan kiến trúc

```text
Kết quả Athena + Lifecycle Rules + Freshness (từ Phần 1)
        │
        ▼
[ Lambda: normalize-evidence ]  ──► Kiểm tra khớp schemas/evidence-bundle.json
        │                            & lọc chuỗi nhạy cảm / prompt-injection
        ▼
[ Lambda: evaluate-rules ]
   ├── Bucket Governance Checks  (Thiếu Lifecycle, Abort Multipart, Noncurrent Versions)
   ├── Object Lock / Legal Hold  (Rủi ro HIGH → ESCALATE chờ chủ sở hữu duyệt)
   ├── Storage Class Policy      (Ngưỡng 128 KiB, tách Age vs Access Evidence, 30/90/180 ngày)
   └── Lifecycle Merge & Diff    (Kiểm tra trùng ID, xung đột mốc ngày, sinh Unified Diff)
        │
        ▼
Bedrock Advisor & Step Functions PolicyGate (Phần 3)
```

---

#### Bước 1: Đóng gói mã nguồn cho AWS Lambda

Cả hai hàm Lambda đều chạy bằng thư viện chuẩn Python (hàm `normalize_evidence.py` có sẵn cơ chế kiểm tra schema thuần Python khi deploy không kèm thư viện C/Rust). Chạy lệnh dưới đây để nén `src/lifecycle_advisor` và `schemas/` thành file ZIP chuẩn dấu `/` cho môi trường Linux trên AWS Lambda:

```powershell
python -c "import zipfile, pathlib; z=zipfile.ZipFile('rule-engine-lambda.zip','w',zipfile.ZIP_DEFLATED); [z.write(p, p.relative_to('src').as_posix()) for p in pathlib.Path('src/lifecycle_advisor').rglob('*.py')]; [z.write(p, p.as_posix()) for p in pathlib.Path('schemas').rglob('*.json')]; z.close(); print('ZIP OK')"
```

{{% notice note %}}
Dùng `zipfile` của Python với `.as_posix()` giúp tránh lỗi dấu gạch ngược (`\`) của Windows trong file ZIP khi chạy trên AWS Lambda Linux.
{{% /notice %}}

---

#### Bước 2: Triển khai & Kiểm thử Lambda `normalize-evidence`

1. Mở [AWS Lambda Console](https://us-east-1.console.aws.amazon.com/lambda/home?region=us-east-1#/functions) tại Region **us-east-1**.
2. Nhấn **Create function** (**Create Event Function**):
   + Chọn **Author from scratch**.
   + **Function name:** `normalize-evidence`
   + **Runtime source:** `AWS-managed runtimes` → **Runtime:** `Python 3.12`
   + **Architecture:** `x86_64`
   + **Permissions:** Mở phần chọn Execution role, chọn **Use an existing role** → `S3DataLifecycleAdvisorLifecycleReader`.
   + Nhấn **Create Event Function**.

![Tạo hàm normalize-evidence trên Lambda Console](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-normalize-created.jpg)

3. Tại tab **Code**, chọn **Upload from** → **.zip file** và tải lên file `rule-engine-lambda.zip`.
4. Kéo xuống mục **Runtime settings**, nhấn **Edit**, đổi **Handler** thành:
   `lifecycle_advisor.handlers.normalize_evidence.handler`
   rồi nhấn **Save settings**.
5. Chuyển sang tab **Test**, chọn **Create new event**, đặt tên `ValidAthenaInput`, dán đoạn JSON bên dưới rồi nhấn **Test**:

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

6. Kiểm tra trạng thái **Executing function: succeeded** và xác nhận JSON đầu ra có `object_groups` hợp lệ theo `schemas/evidence-bundle.json`.

![Kết quả Test thành công của normalize-evidence](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-normalize-test-ok.png)

---

#### Bước 3: Triển khai & Kiểm thử Lambda `evaluate-rules`

1. Quay lại **Event Functions** trên [AWS Lambda Console](https://us-east-1.console.aws.amazon.com/lambda/home?region=us-east-1#/functions) và nhấn **Create function**:
   + **Function name:** `evaluate-rules`
   + **Runtime:** `Python 3.12`
   + **Architecture:** `x86_64`
   + **Execution role:** **Use an existing role** → `S3DataLifecycleAdvisorLifecycleReader`.
   + Nhấn **Create Event Function**.

![Tạo hàm evaluate-rules trên Lambda Console](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-evaluate-create.jpg)

2. Tại tab **Code**, upload lại chính file `rule-engine-lambda.zip`.
3. Vào **Runtime settings** → **Edit**, đổi **Handler** thành:
   `lifecycle_advisor.handlers.evaluate_rules.handler`
   rồi nhấn **Save settings**.
4. Mở tab **Test**, tạo sự kiện mới `EvaluateStandardIA` dùng payload đã chuẩn hóa bên dưới (có trường `object_groups`) và nhấn **Test**:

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
Kiểm tra kết quả trả về **Executing function: succeeded** kèm `"decision": "RECOMMEND"`, đề xuất `STANDARD_TO_IA` cho `reports/monthly/`, và `lifecycle_merge.diff` thể hiện rule mới được nối thêm mà vẫn giữ nguyên `abort-multipart`.
{{% /notice %}}

![Kết quả Test thành công của evaluate-rules](/images/5-Workshop/5.4-Part2-Rule-Engine/lambda-evaluate-test-ok.jpg)

---

#### Bước 4: Kiểm chứng toàn bộ tình huống biên bằng Unit Tests

Chạy bộ `unittest` ở local để kiểm chứng đầy đủ 13 test cases: object `< 128 KiB`, thiếu access evidence, Object Lock, inventory quá hạn (`STALE`), lọc prompt injection và xung đột Lifecycle Merge:

```powershell
python -m unittest discover -s tests\unit -v
```

Xác nhận toàn bộ **13 test cases** đều pass (`Ran 13 tests ... OK`).
