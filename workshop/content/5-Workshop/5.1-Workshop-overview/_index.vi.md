---
title: "Tổng quan & Kiến trúc"
date: 2026-12-16
weight: 1
chapter: false
pre: " <b> 5.1. </b> "
---

#### Bài toán

- `LastModifiedDate` trong S3 Inventory là **tuổi** của object, không phải **mức truy cập**. Chuyển dữ liệu chỉ dựa vào tuổi có thể gây phí truy xuất và độ trễ khôi phục.
- Object dưới **128 KiB** mặc định không được transition; ép chuyển có thể tốn hơn tiết kiệm.
- `PutBucketLifecycleConfiguration` **ghi đè** toàn bộ cấu hình; rule mới phải được hợp nhất và kiểm tra xung đột.
- Object key và tag là **dữ liệu không đáng tin** (prompt injection).

#### Bốn ranh giới (boundary)

| Boundary | Tài nguyên | Quy tắc |
|---|---|---|
| Source data | `SourceBucket` (versioning, Block Public Access, SSE-S3) | Role của Advisor chỉ đọc metadata và cấu hình |
| Analytics data | `InventoryBucket`, `QueryResultsBucket`, Glue Data Catalog, Athena Workgroup | Inventory và kết quả truy vấn hết hạn sau 30 ngày |
| Orchestration & AI | Step Functions, 9 hàm Lambda, Amazon Bedrock (`global.amazon.ergo-1.0`) | Model chỉ nhận bản tóm tắt đã chuẩn hóa và che dữ liệu nhạy cảm |
| Human approval | `ReportBucket` (`reports/*`), Amazon SNS | Con người duyệt mọi đề xuất |

#### Luồng dữ liệu (Step Functions)

`ValidateInput` → `CheckFreshness` → (`STALE` → báo cáo) → `RunAthenaQueries` → `ReadLifecycleConfig` → `NormalizeEvidence` → `EvaluateRules` → `CallBedrockAdvisor` → `ValidateAdvisorOutput` → `PolicyGate` → `GenerateReport` → email SNS.

#### Nguyên tắc an toàn

1. **Quy tắc xác định trước:** ngưỡng kích thước, thời gian lưu tối thiểu (30 / 90 / 180 ngày), Object Lock / Legal Hold và xung đột lifecycle do code quyết định, không phải model.
2. **AI bị khóa bằng schema:** model phải trả đúng 7 trường; sai sẽ thành `NEEDS_REVIEW`.
3. **Không nâng cấp quyết định:** policy gate không bao giờ biến `ESCALATE` hoặc `REJECT` của Rule Engine thành `RECOMMEND`.
4. **Đặc quyền tối thiểu:** không role nào có `s3:DeleteObject` hay `s3:PutBucketLifecycleConfiguration` trên source bucket.
5. **Hạ tầng dưới dạng code:** AWS CDK (Python) với sáu stack: Storage, IAM, Analytics, Notification, Workflow, Observability.

{{% notice note %}}
Amazon Bedrock được gọi ở `us-west-1` qua cross-region inference profile; mọi tài nguyên khác ở `us-east-1`.
{{% /notice %}}
