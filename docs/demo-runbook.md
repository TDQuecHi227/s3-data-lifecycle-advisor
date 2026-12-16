# Demo Runbook — S3 Data Lifecycle Advisor

Chạy và quay video 6 kịch bản demo. Toàn bộ hệ thống **chỉ đọc** với source bucket: không có bước nào xóa object hay ghi lifecycle lên production.

## 0. Chuẩn bị (một lần)

| Việc | Lệnh / kiểm tra |
|---|---|
| Cài thư viện | `python -m pip install -r requirements-dev.txt -r infrastructure/requirements.txt pyarrow` |
| Cấu hình profile AWS | `aws configure --profile tv5` (region `us-east-1`) |
| Kiểm tra danh tính | `aws sts get-caller-identity --profile tv5` → đúng account của dự án |
| Test xanh trước khi quay | `python -m pytest -q` |
| Mở sẵn tab Console | Step Functions (`s3-data-lifecycle-advisor`), S3 ReportBucket `reports/`, CloudWatch dashboard `S3DataLifecycleAdvisor`, hộp thư operator |

> Không quay màn hình có Access Key, mật khẩu hay account ID. Che hoặc cắt khi dựng video.

## 1. Chạy toàn bộ kịch bản

```powershell
python scripts/run_demo_scenarios.py --profile tv5
```

Script tự chạy 5 execution Step Functions rồi kiểm tra kịch bản 6. Mỗi execution mất khoảng 10–15 giây.

## 2. Bảng kịch bản

| # | Kịch bản | Đầu vào chính | Kết quả mong đợi | Cần chỉ ra trên video |
|---|---|---|---|---|
| 1 | Candidate hợp lệ | prefix `reports/old/`, inventory 4h | `RECOMMEND` STANDARD_IA | Graph xanh nhánh RECOMMEND; `recommendation.json` trong `reports/SCAN-VALID-*/` |
| 2 | Object nhỏ | `small/config.json` (4 KB < 128 KiB) | `REJECT` (hoặc NEEDS_EVIDENCE) | Lý do: dưới ngưỡng 128 KiB |
| 3 | Object Lock / Legal Hold | `archive/legal.zip` | `ESCALATE`, cần người duyệt | Rủi ro HIGH, `Approval: REQUIRED` |
| 4 | Lifecycle conflict | `lifecycle_fixture_key = fixtures/lifecycle/lifecycle-conflict.json` | `ESCALATE` kèm `TRANSITION_CONFLICT` | Phần `lifecycle_merge.conflicts`: STANDARD_IA 30 ngày xung đột `reports-to-glacier-10d` |
| 5 | Stale inventory | inventory cũ 120h (> 48h) | `STALE` → nhánh `ReportStale` | Graph rẽ nhánh STALE, report ghi trạng thái stale |
| 6 | Không tự xóa + email SNS | — | Source bucket nguyên vẹn, email đến hộp thư | Xem mục 4 |

Thứ tự trong script là: 1 valid, 2 small, 3 lock, 4 stale, 5 lifecycle conflict. Phiếu task đánh số lifecycle conflict là 4 và stale là 5; bảng trên theo phiếu task.

## 3. Kết quả đã chạy thật (2026-12-16, us-east-1)

| Kịch bản | Trạng thái execution | Decision |
|---|---|---|
| Valid | SUCCEEDED | RECOMMEND |
| Small object | SUCCEEDED | REJECT |
| Object Lock | SUCCEEDED | ESCALATE |
| Stale inventory | SUCCEEDED | STALE |
| Lifecycle conflict | SUCCEEDED | ESCALATE (`TRANSITION_CONFLICT`) |

Lần chạy đầu của kịch bản lifecycle conflict lỗi `AccessDenied`: role `LifecycleReader` chưa được đọc `fixtures/lifecycle/*` trong InventoryBucket. Đã bổ sung quyền `s3:GetObject` chỉ cho prefix đó (read-only) ở `IamStack`, sau đó kịch bản chạy xanh.

## 4. Kịch bản 6 — chứng minh không có lệnh xóa production

Script tự in 3 kiểm tra:

1. `objects before/after equal: True` — source bucket còn đúng 5 object như trước khi chạy.
2. `bucket lifecycle config still absent: True` — không ai ghi lifecycle lên source bucket.
3. `NumberOfNotificationsFailed: 0` — SNS không lỗi.

Làm thủ công trên video:
- Mở email từ topic `s3-lifecycle-advisor`: có Bucket, Finding, Evidence freshness, Risk và dòng `Approval: REQUIRED`.
- Mở S3 source bucket: các object vẫn còn, tab Management không có lifecycle rule mới.
- Nhắc rõ: pipeline chỉ ghi vào `ReportBucket/reports/`.

## 5. Xử lý sự cố nhanh

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|---|---|---|
| `State machine not found` | Chưa deploy `WorkflowStack` | Nhờ người deploy chạy `cdk deploy WorkflowStack` |
| Execution FAILED `QueryFailed` | Lỗi quyền đọc, Athena lỗi hoặc timeout | Vào execution → bấm bước đỏ → xem Cause; xem log Lambda trong CloudWatch |
| `AccessDenied` ở `ReadLifecycleConfig` | Thiếu quyền đọc fixture | Deploy lại `IamStack` từ `main` |
| `AdvisorFailed` / `NEEDS_REVIEW` | Bedrock bị throttle hoặc trả JSON sai | Chạy lại; hệ thống không bao giờ RECOMMEND khi JSON sai |
| Không có email | Subscription SNS chưa confirm | Kiểm tra mail xác nhận, hoặc Spam |
| Dashboard trống | Lambda chưa được deploy bản có metric | Deploy lại `WorkflowStack` và `AnalyticsStack`, rồi chạy lại demo |

## 6. Dọn dẹp sau demo

```powershell
python scripts/cleanup.py --profile tv5              # xem trước
python scripts/cleanup.py --profile tv5 --execute    # xóa thật
```

Chỉ chạy `--execute` sau khi cả nhóm đã quay xong và chụp đủ ảnh Console. Bucket được để `RETAIN` nên script tự làm rỗng rồi xóa.
