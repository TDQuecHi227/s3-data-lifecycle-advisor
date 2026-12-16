---
title: "Proposal"
date: 2026-12-16
weight: 2
chapter: false
pre: " <b> 2. </b> "
---

## 1. Tổng quan bài toán & Giải pháp đề xuất

### 1.1. Bối cảnh & Tên đề tài
- **Tên tiếng Việt:** Thiết kế hệ thống trợ lý tối ưu vòng đời dữ liệu trên Amazon S3
- **Tên tiếng Anh:** S3 Data Lifecycle Advisor with Amazon Bedrock
- **Nhóm thực hiện:** `5ChangLinhNguLam`
  - Trần Đào Quốc Huy — `23110230`
  - Nguyễn Vũ Quân — `23110294`
  - Lê Vĩnh Thụy — `23110337`
  - Nguyễn Đình Huy — `23110223`
  - Dương Minh Tâm — `23110311`
- **Region triển khai:** `us-east-1` (US East — N. Virginia)

### 1.2. Giải pháp đề xuất
Hệ thống **S3 Data Lifecycle Advisor** phân tích metadata và bằng chứng truy cập (access evidence) của các object trên Amazon S3 để đề xuất Storage Class và Lifecycle Policy tối ưu chi phí theo cơ chế **Human-in-the-loop (con người phê duyệt)**:
- **Thu thập & phân tích dữ liệu:** Kết hợp **S3 Inventory** (danh sách object & metadata định kỳ), **S3 Storage Class Analysis** (xuất CSV tần suất truy cập) và **GetBucketLifecycleConfiguration** (cấu hình hiện tại), catalog qua **AWS Glue Data Catalog** và truy vấn bằng **Amazon Athena**.
- **Quyết định an toàn (Deterministic Rule Engine):** Các điều kiện kỹ thuật (ngưỡng kích thước `128 KiB`, tuổi dữ liệu, thời gian lưu trữ tối thiểu, **Object Lock / Legal Hold**, **noncurrent versions**, phát hiện xung đột rule) được kiểm tra hoàn toàn bằng code xác định trong **AWS Lambda**, điều phối bởi **AWS Step Functions**.
- **Diễn giải bằng AI:** **Amazon Bedrock Runtime (`global.amazon.ergo-1.0`)** chỉ nhận bản tóm tắt đã tổng hợp (không đọc nội dung object) để giải thích lý do, nêu rủi ro/caveats và xuất JSON có kiểm tra schema.
- **Thông báo & phê duyệt:** Báo cáo lưu vào S3 Report Bucket và gửi cảnh báo qua **Amazon SNS** để người vận hành xem xét; hệ thống **tuyệt đối không tự ý xóa object hay ghi đè Lifecycle Configuration trên production**.

## 2. Mục tiêu & Phạm vi dự án

### 2.1. Mục tiêu (Objectives)
1. Tự động hóa việc thu thập và phân tích trạng thái dữ liệu S3 (dung lượng, tuổi object, storage class, noncurrent versions, Object Lock) theo lịch qua Step Functions.
2. Tách bạch rạch ròi giữa dữ liệu tuổi đời (`LastModifiedDate`) và dữ liệu tần suất truy cập (`Storage Class Analysis` / logs) để tránh đề xuất chuyển tier sai.
3. Đề xuất Storage Class/Lifecycle Rule có kèm bằng chứng (`evidence_refs`), mức độ rủi ro (`LOW`/`MEDIUM`/`HIGH`) và bản diff hợp nhất (merge diff) với cấu hình hiện có.
4. Đảm bảo an toàn tuyệt đối ở tầng IAM (Read-Only trên Source Bucket) và kiểm soát đầu ra AI bằng JSON Schema Validation.

### 2.2. Phạm vi MVP (In-Scope)
- Hỗ trợ phân tích **01 Source Bucket mẫu** với 3 nhóm đề xuất chuyển đổi chính:
  1. Bucket chưa có Lifecycle Rule (`MISSING_LIFECYCLE`).
  2. Object `>= 128 KiB`, tuổi `>= 30 ngày`, đang ở `STANDARD` và có access evidence thấp → đề xuất `STANDARD_IA` hoặc `INTELLIGENT_TIERING`.
  3. Nhóm archive dài hạn, ít truy cập, đã kiểm tra điều kiện retention & Object Lock → đề xuất `GLACIER` (min 90 ngày) hoặc `DEEP_ARCHIVE` (min 180 ngày).
- Kiểm tra bổ sung 2 hạng mục governance: **Abort Incomplete Multipart Uploads** và **Noncurrent Version Policy** cho bucket bật Versioning.
- Tích hợp kiểm tra độ tươi dữ liệu (`STALE` > 48 giờ) và phát hiện xung đột rule (`LIFECYCLE_CONFLICT`).

### 2.3. Ngoài phạm vi MVP (Out-of-Scope)
- Không tự động gọi `s3:DeleteObject` hay `s3:PutBucketLifecycleConfiguration` trên production bucket.
- Không đọc nội dung (body) của file trong S3 và không dùng LLM để tự tính giá chính xác.
- Không sử dụng S3 Batch Operations, Bedrock Knowledge Bases, EKS, RDS hay OpenSearch trong bản MVP.

## 3. Vấn đề cụ thể cần giải quyết

1. **Nhầm lẫn giữa `S3 Inventory` và tần suất truy cập:** Nhiều hệ thống đơn giản chỉ nhìn `LastModifiedDate > 90 ngày` rồi chuyển sang Glacier. Thực tế, file không bị sửa đổi vẫn có thể được đọc liên tục; chuyển nhầm sang Glacier sẽ gây trễ khôi phục và phát sinh phí retrieval cao.
2. **Bẫy chi phí cho object nhỏ (`< 128 KiB`):** Từ 09/2024, S3 mặc định chặn chuyển object nhỏ hơn `128 KiB` sang các tier lưu trữ lạnh vì phí transition request và storage overhead có thể làm tổng chi phí tăng thay vì giảm.
3. **Rủi ro ghi đè cấu hình khi dùng `PutBucketLifecycleConfiguration`:** API này thay thế toàn bộ Lifecycle Configuration hiện có. Nếu không đọc, kiểm tra xung đột và merge rule cũ, hệ thống có thể làm mất các chính sách đang chạy.
4. **An toàn dữ liệu & Prompt Injection:** Metadata (tên object, tag) là dữ liệu đầu vào không đáng tin cậy; nếu đưa thẳng cho AI có quyền ghi/xóa sẽ tiềm ẩn rủi ro bị thao túng.

## 4. Kiến trúc tổng thể, Luồng dữ liệu & 5 trụ cột AWS Well-Architected

### 4.1. Kiến trúc & 4 ranh giới bảo mật (Boundaries)

![Architecture](/images/2-Proposal/architecture.png)


Hệ thống triển khai trên Region `us-east-1` và chia thành 4 boundary tách biệt:
1. **Source Data Boundary (`SourceBucket`):** Bật Versioning, Block Public Access, Encryption; advisor chỉ có quyền đọc metadata/configuration.
2. **Analytics Data Boundary (`InventoryBucket`, `QueryResultsBucket`):** Chứa S3 Inventory (Parquet), SCA (CSV) và kết quả Athena; cấu hình Lifecycle tự xóa sau 30 ngày.
3. **Orchestration & AI Boundary (`Step Functions`, `Lambda`, `Bedrock Ergo-1.0`):** Chỉ nhận dữ liệu tổng hợp đã chuẩn hóa (`evidence-bundle.json`), output phải qua `Schema Validator` và `Policy Gate`.
4. **Human Approval Boundary (`ReportBucket`, `Amazon SNS`):** Lưu báo cáo JSON/diff vào `ReportBucket/reports/*` và gửi email để con người phê duyệt trước khi áp dụng thay đổi.

### 4.2. Phân tích 5 trụ cột AWS Well-Architected

| Trụ cột | Cách hệ thống áp dụng thực tế |
| :--- | :--- |
| **1. Operational Excellence** | Hạ tầng triển khai bằng **AWS CDK (Python)** (`StorageStack`, `IamStack`, `AnalyticsStack`, `WorkflowStack`); có `buildspec.yml` kiểm tra tự động (`pytest`, `cdk synth`, JSON schema) và structured JSON logging trên CloudWatch. |
| **2. Security** | Tách 4 bucket với `BlockPublicAccess.BLOCK_ALL`, `enforce_ssl=True`, mã hóa SSE-S3. Áp dụng **IAM Least Privilege**: tách riêng 3 role (`LifecycleReaderRole`, `InventoryAnalyticsReaderRole`, `BedrockAdvisorRole`), **tuyệt đối không cấp `DeleteObject` hay `PutBucketLifecycleConfiguration`**. Chống Prompt Injection bằng tách prompt + JSON Schema validation. |
| **3. Reliability** | **AWS Step Functions** điều phối luồng chạy với `Retry` (backoff có giới hạn) và `Catch` cho lỗi Lambda/Athena/Bedrock; kiểm tra độ tươi dữ liệu (`FRESH` ≤ 48h, `STALE` tự động dừng đề xuất rủi ro); xử lý an toàn trường hợp bucket chưa có Lifecycle (`NoSuchLifecycleConfiguration`). |
| **4. Performance Efficiency** | Lưu S3 Inventory dưới dạng **Parquet** và lọc điều kiện (`is_latest`, `is_delete_marker`, `size`, `last_modified_date`) qua **Athena Workgroup** để giảm lượng dữ liệu quét; dùng kiến trúc Serverless (Lambda + Step Functions) tự co giãn theo lượt chạy. |
| **5. Cost Optimization** | Chỉ gửi bản tóm tắt đã tổng hợp cho **Amazon Bedrock** (không gửi toàn bộ CSV), đặt `temperature=0.0`; bật Lifecycle 30 ngày tự xóa file Inventory cũ và Athena query results; dùng SCA theo prefix (`reports/`) và tag (`data-class=archive`) thay vì toàn bộ bucket. |

## 5. Kế hoạch thực hiện & Phân công nhóm (`30/11/2026 – 20/12/2026`)

| Thành viên | Vai trò | Phạm vi công việc chính |
| :--- | :--- | :--- |
| **Trần Đào Quốc Huy** (`23110230`) | Team Lead / Cloud Architect, IaC & Proposal | Dựng `StorageStack`, `IamStack`, S3 Inventory/SCA trên `us-east-1`; vẽ sơ đồ draw.io `.xml`; viết trọn gói Proposal; nộp FCAJ Submission. |
| **Nguyễn Vũ Quân** (`23110294`) | Data & Analytics Engineer | Tạo bộ `fixtures/` (CSV/Parquet/JSON), dựng Glue Data Catalog & Athena Workgroup, SQL queries, 4 Lambda đầu vào; viết Workshop Phần 1 & Blog #1. |
| **Lê Vĩnh Thụy** (`23110337`) | Backend / Rule Engine | Xây dựng Deterministic Rule Engine, Lifecycle Merge/Diff, 2 Lambda (`normalize_evidence`, `evaluate_rules`), Unit Tests (`pytest`); viết Workshop Phần 2 & Blog #2. |
| **Nguyễn Đình Huy** (`23110223`) | AI & Workflow Engineer | Chốt 4 JSON Schemas, tích hợp Bedrock (`Ergo-1.0`) + Schema Validator, dựng Step Functions, `generate_report` & SNS; viết Workshop Phần 3 & Blog #3. |
| **Dương Minh Tâm** (`23110311`) | FinOps, QA & Integrator | CloudWatch Dashboard, `buildspec.yml`, Integration/Security/Failure Tests, Clean-up; ghép Workshop song ngữ, biên tập `.md` summary & quay Video Demo. |

- **Timeline thực hiện (3 tuần):**
  - *Tuần 1 (`30/11 – 06/12/2026`):* Khởi tạo repo, deploy Storage/IAM trên `us-east-1`, chốt 4 JSON Schemas, tạo Fixtures & Glue/Athena.
  - *Tuần 2 (`07/12 – 13/12/2026`):* Hoàn thiện Rule Engine, Bedrock Advisor, Step Functions, SNS & Unit/Security Tests.
  - *Tuần 3 (`14/12 – 20/12/2026`):* Deploy end-to-end trên AWS, chạy 6 kịch bản Demo, hoàn thiện Proposal, Workshop song ngữ, 3 Blogs và nộp FCAJ Submission / Portal.

## 6. Dự toán chi phí (AWS Pricing Calculator) & Tối ưu chi phí

Chi phí vận hành hệ thống được tính toán trực tiếp trên [AWS Pricing Calculator (`us-east-1`)](https://calculator.aws/#/estimate?id=01a72a395b70f2b5198ba5046a89a0dafbb3db3b) cho kịch bản MVP (~100 lượt quét/tháng):

| Dịch vụ AWS | Kịch bản ước tính (MVP / tháng) | Chi phí ước tính (USD/tháng) | Ghi chú tối ưu |
| :--- | :--- | :---: | :--- |
| **Amazon S3 (4 buckets)** | `10 GB` Standard + `1.000` PUT/LIST + `5.000` GET | $0.24 | Lifecycle tự xóa Inventory & Query Results sau 30 ngày |
| **Amazon Athena** | `100` queries × `10 MB` Parquet (`1 GB` quét/tháng) | $0.00 | Dùng Parquet + filter cột giảm >80% bytes scanned |
| **AWS Lambda** | `1.000` requests, `256 MB`, `2.000 ms` (x86) | $0.00 | Nằm hoàn toàn trong AWS Free Tier (1M requests/tháng) |
| **AWS Step Functions** | `100` Standard Workflows × `12` transitions (`1.200` transitions) | $0.00 | Nằm trong AWS Free Tier (4.000 transitions/tháng) |
| **Amazon Bedrock** | Tham chiếu model Amazon Nova (`~1.000` input + `500` output tokens/lần)* | $0.32 | Chỉ gửi JSON summary, không gửi raw CSV; `temperature=0.0` |
| **Amazon SNS** | `100` Email/Email-JSON notifications | $0.00 | Miễn phí 1.000 thông báo email đầu/tháng |
| **Tổng chi phí vận hành Advisor** | **Upfront: $0.00 — 12 tháng: $6.72** | **$0.56 / tháng** | *Chi phí vận hành cực thấp so với mức tiết kiệm khi tối ưu hàng TB dữ liệu S3* |

*\*Lưu ý: Do `Ergo-1.0` chưa tách dòng riêng trong danh mục giao diện AWS Pricing Calculator tại thời điểm lập dự toán, nhóm sử dụng model nhóm Amazon Nova tương đương để ước tính chi phí token tham chiếu.*

## 7. Rủi ro & Phương án giảm thiểu

| Rủi ro | Mức độ | Phương án giảm thiểu trong thiết kế |
| :--- | :---: | :--- |
| **AI đề xuất sai / tự ý xóa dữ liệu** | Cao | IAM chặn tuyệt đối quyền `DeleteObject` & `PutBucketLifecycleConfiguration`; Rule Engine kiểm tra điều kiện trước khi gọi Bedrock; bắt buộc Human Approval. |
| **Prompt Injection trong object key / tag** | Cao | Tách `SYSTEM` prompt và `UNTRUSTED EVIDENCE`; ép JSON Schema (`additionalProperties: false`); lỗi schema chuyển sang `NEEDS_REVIEW`. |
| **Dữ liệu Inventory bị cũ (`STALE`)** | Trung bình | Kiểm tra `inventory_age_hours`; quá 48 giờ tự động rẽ nhánh `ReportStale`, không sinh đề xuất chuyển/xóa tier. |
| **Ghi đè hoặc xung đột Lifecycle Rule** | Trung bình | Luôn đọc rule hiện có, kiểm tra trùng ID & xung đột ngày chuyển tier (`LIFECYCLE_CONFLICT`), chỉ xuất merge diff để review. |
| **S3 Inventory / SCA cần thời gian chờ** | Thấp | Chuẩn bị bộ `fixtures/` (Parquet/CSV) chạy qua cùng interface Athena/Glue để demo và kiểm thử tức thì. |
