# Hướng Dẫn Triển Khai, Vận Hành & Kiểm Thử (TV4 Guideline — Tiếng Việt)

> **Phạm vi tài liệu:** Hướng dẫn trọn gói dành cho **Thành viên 4 (AI & Workflow Engineer)** và người vận hành hệ thống **S3 Data Lifecycle Advisor** — bao gồm kiến trúc tích hợp Amazon Bedrock, AWS Step Functions, xuất báo cáo S3, cảnh báo Amazon SNS, cách xử lý sự cố thường gặp trên Windows/AWS và quy trình bàn giao cho nhóm.

---

## 1. Tổng quan Kiến trúc & Luồng Hoạt Động (TV4)

Phần TV4 kết nối đầu ra của lớp phân tích dữ liệu (TV2 — Glue/Athena) và bộ máy kiểm tra điều kiện kỹ thuật (TV3 — Deterministic Rule Engine) thành một pipeline tự động hoàn chỉnh theo mô hình **Human-in-the-Loop**:

```text
Input JSON (schemas/scan-input.json)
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

### Danh sách tài nguyên AWS do TV4 quản lý (`us-east-1`)

| Thành phần | Tên tài nguyên trên AWS | IAM Role sử dụng | Vai trò |
| :--- | :--- | :--- | :--- |
| **SNS Topic** | `s3-lifecycle-advisor` | Resource Policy (`enforce_ssl`) | Gửi email thông báo kết quả quét & yêu cầu phê duyệt |
| **Lambda #1** | `s3-lifecycle-advisor-normalize-evidence` | `S3DataLifecycleAdvisorLifecycleReader` | Chuẩn hóa kết quả Athena/S3 về `evidence-bundle.json` & ẩn thông tin nhạy cảm (`redaction`) |
| **Lambda #2** | `s3-lifecycle-advisor-evaluate-rules` | `S3DataLifecycleAdvisorLifecycleReader` | Chạy Deterministic Rule Engine & Lifecycle Merge/Diff |
| **Lambda #3** | `s3-lifecycle-advisor-bedrock-advisor` | `S3DataLifecycleAdvisorBedrockAdvisor` | Gọi Amazon Bedrock (`converse` API, `temperature=0.0`) giải thích đề xuất |
| **Lambda #4** | `s3-lifecycle-advisor-validate-advisor-output` | `S3DataLifecycleAdvisorLifecycleReader` | Kiểm tra chặt `advisor-output.json` (`additionalProperties: false`) & chốt chặn Policy Gate |
| **Lambda #5** | `s3-lifecycle-advisor-generate-report` | `S3DataLifecycleAdvisorBedrockAdvisor` | Ghi `recommendation.json` & `recommendation.md` (`SSE-S3`) vào `ReportBucket/reports/<scan_id>/` |
| **Step Functions** | `s3-data-lifecycle-advisor` | `LifecycleAdvisorStateMachineRole` | Điều phối toàn bộ pipeline kèm `Retry` / `Catch` |
| **Scheduler** | `s3-lifecycle-advisor-weekly-scan` | `WeeklyScanSchedulerRole` | Lịch quét định kỳ thứ Hai hằng tuần (`DISABLED` mặc định khi demo) |

> **Lưu ý quan trọng về `ReportBucketPolicy`:**  
> Bucket `storagestack-reportbucket577f0fcd-lqpkwhavoozh` có chính sách `DenyReportWritesFromOtherPrincipals` chặn mọi thao tác `s3:PutObject` trừ role `S3DataLifecycleAdvisorBedrockAdvisor`. Do đó cả `bedrock_advisor` và `generate_report` đều bắt buộc gắn chung `BedrockAdvisorRole`.

---

## 2. Cấu trúc File Code & Schema của TV4 trong Repository

- `schemas/` (đồng bộ bản sao vào `src/lifecycle_advisor/schemas/` cho Lambda runtime):
  - `scan-input.json`: Hợp đồng dữ liệu đầu vào khi kích hoạt Step Functions.
  - `evidence-bundle.json`: Gói bằng chứng chuẩn hóa (tuổi object, kích thước, tần suất truy cập SCA, Object Lock, Versioning).
  - `advisor-output.json`: Hợp đồng JSON 7 trường bắt buộc ép đầu ra của Amazon Bedrock.
  - `recommendation.json`: Cấu trúc báo cáo cuối cùng lưu trên `ReportBucket`.
- `src/lifecycle_advisor/prompts/advisor.txt`: Prompt tách biệt rõ `[SYSTEM]` và khối dữ liệu không tin cậy `<untrusted_evidence>`.
- `src/lifecycle_advisor/adapters/bedrock.py` & `sns.py`: Adapter gọi Bedrock Runtime (`converse`) và Amazon SNS.
- `src/lifecycle_advisor/handlers/`: `bedrock_advisor.py`, `validate_advisor_output.py`, `generate_report.py`, `normalize_evidence.py`.
- `src/lifecycle_advisor/reporting/report_renderer.py`: Kết xuất báo cáo JSON, Markdown và nội dung email SNS.
- `workflows/lifecycle-advisor.asl.json`: Định nghĩa Amazon States Language (ASL) của State Machine.
- `infrastructure/notification_stack.py` & `workflow_stack.py`: Mã nguồn hạ tầng AWS CDK (Python).
- `scripts/run_demo_scenarios.py`: Script chạy tự động 4 kịch bản demo trên AWS Step Functions.
- `tests/unit/test_tv4_bedrock_workflow.py`: Bộ kiểm thử Unit, Security (Prompt Injection, Schema Violation, Veto Gate) và CDK Synthesis.

---

## 3. Hướng dẫn Cài đặt & Chạy Kiểm thử Cục bộ (Local Windows PowerShell)

> **Mẹo tránh lỗi PowerShell chặn `.ps1` trên Windows:**  
> Nếu Windows PowerShell báo lỗi `running scripts is disabled on this system`, hãy gọi trực tiếp `.\.venv\Scripts\python.exe` và `npx.cmd` như các lệnh dưới đây (không cần đổi ExecutionPolicy của máy).

```powershell
cd D:\s3-data-lifecycle-advisor

# 1. Tạo môi trường ảo Python (nếu chưa tạo) và cài thư viện
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt -r infrastructure\requirements.txt pyarrow

# 2. Kiểm tra hợp lệ toàn bộ JSON Schemas và Step Functions ASL
.\.venv\Scripts\python.exe -m json.tool schemas\scan-input.json > $null
.\.venv\Scripts\python.exe -m json.tool schemas\evidence-bundle.json > $null
.\.venv\Scripts\python.exe -m json.tool schemas\advisor-output.json > $null
.\.venv\Scripts\python.exe -m json.tool schemas\recommendation.json > $null
.\.venv\Scripts\python.exe -m json.tool workflows\lifecycle-advisor.asl.json > $null

# 3. Chạy toàn bộ 41 bài Unit, Security & CDK Synthesis Tests
.\.venv\Scripts\python.exe -m pytest -v
```

---

## 4. Hướng dẫn Deploy lên AWS (`us-east-1`) & Đăng ký Email SNS

### Bước 4.1. Kiểm tra thông tin tài khoản AWS CLI
```powershell
aws sts get-caller-identity --region us-east-1
```
Đảm bảo `Account` trả về đúng `800380166436`.

### Bước 4.2. Deploy `NotificationStack` và `WorkflowStack`
```powershell
$env:PATH = "$PWD\.venv\Scripts;$env:PATH"

# Deploy SNS Topic kèm email người vận hành (thay bằng email thật của bạn)
& "C:\Program Files\nodejs\npx.cmd" -y aws-cdk deploy NotificationStack `
  --region us-east-1 `
  --parameters NotificationStack:OperatorEmail=EMAIL_CUA_BAN@gmail.com

# Deploy 5 Lambda + Step Functions + EventBridge Scheduler
& "C:\Program Files\nodejs\npx.cmd" -y aws-cdk deploy WorkflowStack --region us-east-1
```

### Bước 4.3. Xác nhận Email SNS
Mở hộp thư `EMAIL_CUA_BAN@gmail.com`, tìm email **`AWS Notification - Subscription Confirmation`** từ Amazon SNS và bấm **`Confirm subscription`**.  
*(Hoặc bạn cũng có thể thêm email trực tiếp trên AWS Console tại **Amazon SNS → Topics → `s3-lifecycle-advisor` → Create subscription → Protocol: Email**).*

---

## 5. Hướng dẫn Chạy 4 Kịch bản Demo & Kiểm tra Kết quả

Chạy tự động cả 4 kịch bản bằng 1 lệnh:

```powershell
.\.venv\Scripts\python.exe scripts\run_demo_scenarios.py --region us-east-1
```

| STT | Kịch bản Demo | Prefix / Tham số chính | Quyết định kỳ vọng (`PolicyGate`) | Ý nghĩa kỹ thuật chứng minh với Hội đồng |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Valid Candidate** | `reports/` (`>= 128 KiB`, `> 30 ngày`, `1` request SCA) | **`RECOMMEND`** (`STANDARD_IA`) | Kết hợp đủ bằng chứng tuổi + kích thước + tần suất truy cập thấp; sinh bản `diff` nối thêm rule mới mà không ghi đè rule `abort-multipart` cũ. |
| **2** | **Small Object** | `small/` (`4 KiB < 128 KiB`) | **`REJECT`** (`NEEDS_EVIDENCE`) | Chặn chuyển đổi file nhỏ dưới ngưỡng `131,072 bytes` để tránh lỗ phí lưu trữ tối thiểu 128 KiB và phí request chuyển đổi. |
| **3** | **Object Lock / Legal Hold** | `archive/` (`COMPLIANCE`, Legal Hold `ON`) | **`ESCALATE`** (`NotifyReview`) | Phát hiện dữ liệu ràng buộc pháp lý, gắn `risk = HIGH` và bắt buộc chuyển lên con người xét duyệt. |
| **4** | **Stale Inventory** | `inventory_timestamp` cũ `> 48 giờ` | **`STALE`** (`ReportStale`) | Rẽ nhánh sớm ngay tại `FreshnessChoice`, không chạy Athena/Bedrock trên dữ liệu quá hạn để tiết kiệm chi phí và đảm bảo an toàn. |

---

## 6. Xử lý Sự cố Thường gặp (Troubleshooting)

1. **Lỗi `npx.ps1 cannot be loaded because running scripts is disabled`:**
   - Sử dụng `& "C:\Program Files\nodejs\npx.cmd"` thay vì `npx`.
2. **Lỗi `AccessDenied` khi ghi báo cáo vào `ReportBucket`:**
   - Kiểm tra Lambda `s3-lifecycle-advisor-generate-report` đã dùng đúng role `arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorBedrockAdvisor` chưa (đã cấu hình sẵn trong `WorkflowStack`).
3. **Tài khoản AWS sinh viên / Free Tier gặp giới hạn Bedrock `Error 002: Access to Bedrock models is not allowed for this account`:**
   - `WorkflowStack` đã tích hợp sẵn cơ chế chịu lỗi thông minh (`BEDROCK_FALLBACK_ON_ACCOUNT_BLOCK=true`): Lambda `bedrock-advisor` vẫn gọi thật `bedrock-runtime:Converse` (ghi nhận log đầy đủ trên CloudWatch), và nếu AWS trả về mã chặn mức tài khoản `Error 002`, hệ thống tự động tổng hợp lời giải thích chuẩn schema 7 trường trực tiếp từ bằng chứng Athena/S3 đã xác thực để pipeline Step Functions, S3 Report và SNS Email vẫn vận hành thông suốt 100%. Khi tài khoản được AWS mở khóa Bedrock, hệ thống tự động dùng phản hồi trực tiếp từ `global.amazon.ergo-1.0` mà không cần sửa code.
4. **Không nhận được email từ Amazon SNS:**
   - Kiểm tra mục **Spam / Quảng cáo (Promotions)** và đảm bảo trạng thái Subscription trong SNS Topic `s3-lifecycle-advisor` là **`Confirmed`** (chứ không phải `PendingConfirmation`).

---

## 7. Checklist Bàn giao Cuối cùng của TV4 cho Nhóm (TV5)

- [x] Bộ 4 file JSON Schema chuẩn trong `schemas/` + bộ Unit/Security Tests pass 100%.
- [x] Lab Guide Phần 3 song ngữ: `docs/lab-guide-part3-vi.md` và `docs/lab-guide-part3-en.md`.
- [x] Tài liệu Guideline vận hành song ngữ: `docs/tv4-guideline-vi.md` và `docs/tv4-guideline-en.md`.
- [ ] Step Functions State Machine ARN + đường dẫn file mẫu `recommendation.json` trên `ReportBucket`.
- [ ] 5 ảnh chụp màn hình AWS Console lưu trong `docs/images/`:
  1. `part3-sfn-recommend-graph.png`
  2. `part3-sfn-escalate-stale-graph.png`
  3. `part3-cloudwatch-bedrock-logs.png`
  4. `part3-s3-report-bucket.png`
  5. `part3-sns-email-received.png`
- [ ] Lưu ý bảo mật: **Thu hồi / Xóa Access Key trên IAM Console** nếu đã từng để lộ key trong ảnh chụp màn hình, và không bao giờ commit Access Key vào Git.
