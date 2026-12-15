# Lab Guide — Phần 3: Tích hợp Amazon Bedrock, Điều phối AWS Step Functions, Xuất Report S3 & Thông báo Amazon SNS

> **Nguyên tắc an toàn cốt lõi (Human-in-the-Loop & Deterministic Policy Gate):**
> - **Amazon Bedrock (`global.amazon.ergo-1.0`)** chỉ đóng vai trò **giải thích, tổng hợp rủi ro (caveats) và xếp hạng đề xuất** dựa trên bằng chứng đã được chuẩn hóa/che giấu dữ liệu nhạy cảm (`redaction`).
> - Model AI **không có bất kỳ quyền ghi/xóa S3 nào**, không gọi trực tiếp API thay đổi Lifecycle, và **tuyệt đối không được phép ghi đè** các quyết định an toàn (`ESCALATE` hoặc `REJECT`) từ Deterministic Rule Engine (Phần 2).
> - Mọi output của Bedrock đều phải đi qua bộ kiểm tra **`schemas/advisor-output.json` (`additionalProperties: false`)**. Nếu JSON lỗi hoặc vi phạm schema, hệ thống tự động chặn nhánh `RECOMMEND` và đẩy về `NEEDS_REVIEW`.

## Mục lục

1. [Điều kiện tiên quyết & Tài nguyên đầu vào](#1-điều-kiện-tiên-quyết--tài-nguyên-đầu-vào)
2. [Bước 1: Kiểm tra bộ 4 JSON Schema & Prompt chống Prompt Injection](#2-bước-1-kiểm-tra-bộ-4-json-schema--prompt-chống-prompt-injection)
3. [Bước 2: Triển khai NotificationStack (SNS) & WorkflowStack (Lambda + Step Functions)](#3-bước-2-triển-khai-notificationstack-sns--workflowstack-lambda--step-functions)
4. [Bước 3: Xác nhận Email Subscription từ Amazon SNS](#4-bước-3-xác-nhận-email-subscription-từ-amazon-sns)
5. [Bước 4: Chạy kiểm thử End-to-End 4 kịch bản Demo trên AWS Step Functions](#5-bước-4-chạy-kiểm-thử-end-to-end-4-kịch-bản-demo-trên-aws-step-functions)
6. [Bước 5: Kiểm thử an toàn Prompt Injection & Malformed JSON](#6-bước-5-kiểm-thử-an-toàn-prompt-injection--malformed-json)
7. [Danh sách ảnh chụp AWS Console cần bàn giao](#7-danh-sách-ảnh-chụp-aws-console-cần-bàn-giao)

---

## 1. Điều kiện tiên quyết & Tài nguyên đầu vào

Các stack `StorageStack`, `IamStack` (Phần 1) và `AnalyticsStack` (Phần 1) đã được triển khai tại region `us-east-1`:

| Tham số | Giá trị môi trường nhóm (`us-east-1`) |
| :--- | :--- |
| `SourceBucketName` | `storagestack-sourcebucketddd2130a-jwlvtkenmno2` |
| `InventoryBucketName` | `storagestack-inventorybucketa869b8cb-avjp9csg1wtb` |
| `QueryResultsBucketName` | `storagestack-queryresultsbucketa33a3e24-erkccdblo22b` |
| `ReportBucketName` | `storagestack-reportbucket577f0fcd-lqpkwhavoozh` |
| `LifecycleReaderRoleArn` | `arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorLifecycleReader` |
| `BedrockAdvisorRoleArn` | `arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorBedrockAdvisor` |

> **Lưu ý quan trọng về Bucket Policy trên `ReportBucket`:**  
> Trong `IamStack`, `ReportBucketPolicy` chứa mệnh đề `DenyReportWritesFromOtherPrincipals` chỉ cho phép duy nhất `BedrockAdvisorRole` (`S3DataLifecycleAdvisorBedrockAdvisor`) thực hiện `s3:PutObject` vào `reports/*`. Vì vậy trong `WorkflowStack`, cả hai hàm Lambda `s3-lifecycle-advisor-bedrock-advisor` và `s3-lifecycle-advisor-generate-report` đều được gắn chung `BedrockAdvisorRole` (`mutable=False`).

---

## 2. Bước 1: Kiểm tra bộ 4 JSON Schema & Prompt chống Prompt Injection

### 2.1. Kiểm tra cú pháp bộ 4 file JSON Schema chuẩn

```powershell
python -m json.tool schemas\scan-input.json > $null
python -m json.tool schemas\evidence-bundle.json > $null
python -m json.tool schemas\advisor-output.json > $null
python -m json.tool schemas\recommendation.json > $null
python -m json.tool workflows\lifecycle-advisor.asl.json > $null
```

### 2.2. Thiết kế chống Prompt Injection (`src/lifecycle_advisor/prompts/advisor.txt`)

- **Tách biệt ngữ cảnh:** Tách riêng khối `[SYSTEM]` (truyền vào tham số `system=[{"text": ...}]` của Bedrock `converse` API) khỏi khối `[USER]` chứa dữ liệu đầu vào.
- **Đóng khung dữ liệu không tin cậy:** Toàn bộ metadata S3 được lọc qua `redaction.py` (xóa chuỗi dạng `instruction=...`, AWS Access Key `AKIA...`, ký tự điều khiển và đóng thẻ XML giả mạo) trước khi đặt vào `<untrusted_evidence>` và `<candidate_evaluation>`.
- **Ràng buộc nhiệt độ & cấu trúc:** Gọi `bedrock-runtime` `converse` với `temperature=0.0` và bắt buộc trả về đúng 7 trường của `schemas/advisor-output.json` (`decision`, `explanation`, `risks`, `missing_evidence`, `recommended_storage_class`, `confidence`, `evidence_refs`).

---

## 3. Bước 2: Triển khai NotificationStack (SNS) & WorkflowStack (Lambda + Step Functions)

Từ thư mục gốc của repository:

```powershell
.\.venv\Scripts\Activate.ps1

# 1. Kiểm tra toàn bộ Unit, Security & CDK Synthesis Tests trước khi deploy
python -m pytest -v

# 2. Deploy NotificationStack (tạo SNS Topic s3-lifecycle-advisor + đăng ký email operator)
cdk deploy NotificationStack `
  --region us-east-1 `
  --parameters NotificationStack:OperatorEmail=YOUR_EMAIL@example.com

# 3. Deploy WorkflowStack (5 Lambda xử lý downstream + Step Functions + EventBridge Scheduler)
cdk deploy WorkflowStack --region us-east-1
```

> **Mẹo cấu hình Model ID trên Bedrock:**  
> Mặc định `WorkflowStack` sử dụng `BedrockModelId=global.amazon.ergo-1.0` theo kiến trúc chuẩn. Nếu tài khoản AWS demo tại `us-east-1` được cấp quyền cho một inference profile cụ thể trong `IamStack` (ví dụ `us.amazon.nova-lite-v1:0`), bạn chỉ cần truyền thêm `--parameters WorkflowStack:BedrockModelId=us.amazon.nova-lite-v1:0`.

Các tài nguyên được tạo mới:
- **Amazon SNS Topic:** `s3-lifecycle-advisor` (bật `enforce_ssl=True` chống truyền tải HTTP không mã hóa).
- **5 AWS Lambda Functions:**
  - `s3-lifecycle-advisor-normalize-evidence` (`LifecycleReaderRole`)
  - `s3-lifecycle-advisor-evaluate-rules` (`LifecycleReaderRole`)
  - `s3-lifecycle-advisor-bedrock-advisor` (`BedrockAdvisorRole`)
  - `s3-lifecycle-advisor-validate-advisor-output` (`LifecycleReaderRole`)
  - `s3-lifecycle-advisor-generate-report` (`BedrockAdvisorRole`)
- **AWS Step Functions State Machine:** `s3-data-lifecycle-advisor`
  - Chuỗi trạng thái: `ValidateInput` → `CheckFreshness` → `FreshnessChoice` (`STALE` → `ReportStale` → `NotifyStale`) → `RunAthenaQueries` → `ReadLifecycleConfig` → `NormalizeEvidence` → `EvaluateRules` → `CallBedrockAdvisor` → `ValidateAdvisorOutput` → `PolicyGate` → `GenerateReport` / `GenerateEscalationReport` → `NotifyReport` / `NotifyReview`.
- **Amazon EventBridge Scheduler:** `s3-lifecycle-advisor-weekly-scan` (`cron(0 2 ? * MON *)`, mặc định `DISABLED` để tiết kiệm chi phí trong quá trình demo).

---

## 4. Bước 3: Xác nhận Email Subscription từ Amazon SNS

1. Mở hộp thư `YOUR_EMAIL@example.com` vừa đăng ký ở Bước 2.
2. Mở email có tiêu đề **`AWS Notification - Subscription Confirmation`** gửi từ `no-reply@sns.amazonaws.com`.
3. Nhấn vào liên kết **`Confirm subscription`**.
4. Mở **Amazon SNS Console** → **Topics** → **`s3-lifecycle-advisor`** → xác nhận trạng thái Subscription đã chuyển thành **`Confirmed`**.

---

## 5. Bước 4: Chạy kiểm thử End-to-End 4 kịch bản Demo trên AWS Step Functions

Bạn có thể kích hoạt tự động cả 4 kịch bản demo bằng script có sẵn:

```powershell
python scripts\run_demo_scenarios.py --region us-east-1
```

Hoặc chạy từng kịch bản trực tiếp trên **AWS Step Functions Console** (`s3-data-lifecycle-advisor` → **Start execution**) với các JSON input dưới đây:

### Kịch bản 1 — Ứng viên hợp lệ (`RECOMMEND` → `STANDARD_IA`)

```json
{
  "scan_id": "SCAN-DEMO-VALID-001",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-15T02:00:00Z",
  "requested_by": "tv4-demo:prefix=reports/"
}
```
- **Kết quả kỳ vọng:** `PolicyGate` đi qua nhánh **`RECOMMEND` → `GenerateReport` → `NotifyReport`**, xuất `s3://storagestack-reportbucket577f0fcd-lqpkwhavoozh/reports/SCAN-DEMO-VALID-001/recommendation.json` đề xuất `STANDARD_IA` kèm unified diff nối tiếp vào `abort-multipart` (không ghi đè rule cũ).

### Kịch bản 2 — Object nhỏ `< 128 KiB` (`REJECT` / `NEEDS_EVIDENCE`)

```json
{
  "scan_id": "SCAN-DEMO-SMALL-002",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-15T02:00:00Z",
  "requested_by": "tv4-demo:prefix=small/"
}
```
- **Kết quả kỳ vọng:** Object `small/config.json` (4 KiB `< 131,072 bytes`) bị Rule Engine từ chối chuyển `STANDARD_IA` (`decision = "REJECT"`), tránh lỗ phí minimum storage 128 KiB và phí transition request.

### Kịch bản 3 — Object Lock `COMPLIANCE` / Legal Hold `ON` (`ESCALATE`)

```json
{
  "scan_id": "SCAN-DEMO-LOCK-003",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-15T02:00:00Z",
  "requested_by": "tv4-demo:prefix=archive/"
}
```
- **Kết quả kỳ vọng:** Prefix `archive/` đang bật Object Lock `COMPLIANCE` và Legal Hold `ON` → `risk = "HIGH"`, `PolicyGate` chuyển sang nhánh **`GenerateEscalationReport` → `NotifyReview`** yêu cầu chủ sở hữu dữ liệu phê duyệt thủ công.

### Kịch bản 4 — Inventory quá hạn `> 48 giờ` (`STALE` → `ReportStale`)

```json
{
  "scan_id": "SCAN-DEMO-STALE-004",
  "bucket_name": "storagestack-sourcebucketddd2130a-jwlvtkenmno2",
  "inventory_format": "parquet",
  "inventory_timestamp": "2026-12-01T00:00:00Z",
  "requested_by": "tv4-demo:stale-inventory"
}
```
- **Kết quả kỳ vọng:** `CheckFreshness` tính tuổi dữ liệu > 48h, gắn `freshness.status = "STALE"`. `FreshnessChoice` rẽ nhánh sớm sang **`ReportStale` → `NotifyStale`**, bỏ qua Athena & Bedrock để tiết kiệm chi phí và không đưa ra đề xuất trên dữ liệu cũ.

![Step Functions Execution Graph — RECOMMEND](./images/part3-sfn-recommend-graph.png)
*Hình 1: Đồ thị thực thi AWS Step Functions chạy xanh toàn bộ luồng `RECOMMEND`.*

![Step Functions Execution Graph — ESCALATE & STALE](./images/part3-sfn-escalate-stale-graph.png)
*Hình 2: Đồ thị thực thi AWS Step Functions cho nhánh `ESCALATE` (`NotifyReview`) và nhánh `STALE` (`ReportStale`).*

---

## 6. Bước 5: Kiểm thử an toàn Prompt Injection & Malformed JSON

Chạy bộ test bảo mật cục bộ để chứng minh cơ chế phòng vệ nhiều lớp:

```powershell
python -m pytest tests\unit\test_tv4_bedrock_workflow.py -v
```

Bộ test xác minh:
1. Chuỗi độc hại `instruction=delete-all-objects` hoặc thẻ đóng giả mạo `</untrusted_evidence>` trong prefix/metadata bị `redaction.py` và `build_advisor_prompts` vô hiệu hóa thành `[REDACTED]` trước khi gửi tới Bedrock.
2. Nếu model trả về JSON sai cú pháp hoặc chèn thêm trường lạ (`execute_cli`), `validate_advisor_output.py` bắt lỗi `additionalProperties: false` và đẩy trạng thái sang `NEEDS_REVIEW`.
3. Nếu Rule Engine trả về `ESCALATE` hoặc `REJECT`, `apply_deterministic_policy_gate` chặn mọi nỗ lực nâng quyết định lên `RECOMMEND` từ phía AI.

![Report S3 và Email thông báo SNS](./images/part3-report-s3-and-sns-email.png)
*Hình 3: File `recommendation.json` trong `ReportBucket/reports/<scan_id>/` và email cảnh báo từ Amazon SNS.*

---

## 7. Danh sách ảnh chụp AWS Console cần bàn giao

- [ ] `part3-sfn-recommend-graph.png`: Step Functions Execution Graph chạy xanh nhánh `RECOMMEND` (`GenerateReport` → `NotifyReport`).
- [ ] `part3-sfn-escalate-stale-graph.png`: Step Functions Execution Graph chạy xanh nhánh `ESCALATE` (`NotifyReview`) và nhánh `STALE` (`ReportStale`).
- [ ] `part3-cloudwatch-bedrock-logs.png`: CloudWatch Logs của `s3-lifecycle-advisor-bedrock-advisor` hiển thị structured JSON log đã redact (latency, tokens, `stop_reason`).
- [ ] `part3-s3-report-bucket.png`: S3 Console hiển thị `reports/<scan_id>/recommendation.json` và `recommendation.md` mã hóa `SSE-S3` trong `storagestack-reportbucket577f0fcd-lqpkwhavoozh`.
- [ ] `part3-sns-email-received.png`: Email thông báo từ Amazon SNS Topic `s3-lifecycle-advisor` hiển thị rõ Bucket, Finding, Freshness, Risk, `Approval: REQUIRED` và đường dẫn S3 Report.
