---
title: "Kiểm thử & Xác thực"
date: 2026-12-16
weight: 6
chapter: false
pre: " <b> 5.6. </b> "
---

#### Bộ kiểm thử tự động

| Bộ test | Thư mục | Chứng minh điều gì |
|---|---|---|
| Unit | `tests/unit/` | Decision policy, lifecycle merge, handler, CDK stack, script cleanup, metric |
| Integration | `tests/integration/` | Evidence từ fixture → Rule Engine → Bedrock giả → schema validator → report JSON; report đúng schema và được mã hóa (AES256) |
| Security | `tests/security/` | Prompt injection bị che, bucket ngoài allow-list bị từ chối, output model sai định dạng hoặc thừa trường thành `NEEDS_REVIEW`, Object Lock / Legal Hold và xung đột lifecycle không bao giờ ra `RECOMMEND`, **0 lời gọi API thay đổi dữ liệu** |
| Failure | `tests/failure/` | Inventory cũ (> 48 giờ), Athena timeout và truy vấn lỗi, Bedrock bị throttle, JSON Bedrock sai |

```powershell
python -m pytest -q
```

Tại thời điểm viết, 57 test pass. File `tests/unit/test_tv2_data_analytics.py` cần cài thêm `pyarrow`.

#### Tích hợp liên tục (`buildspec.yml`)

AWS CodeBuild chạy lần lượt: `python -m compileall`, kiểm tra cú pháp JSON của `schemas/`, `lifecycle/`, `workflows/`, `pytest` kèm báo cáo JUnit, và `cdk synth`.

#### Quan sát hệ thống

Mỗi Lambda phát custom metric lên CloudWatch (Embedded Metric Format) trong namespace `S3DataLifecycleAdvisor`: `ScansStarted`, `ScansSucceeded`, `ScansFailed`, `InventoryStaleCount`, `RecommendationsGenerated`, `RecommendationsEscalated`, `AdvisorSchemaFailures`, `AthenaQueryFailures`, `BedrockThrottles`, `LifecycleConflictsDetected`. Deploy dashboard bằng:

```powershell
cdk deploy ObservabilityStack
```

{{% notice note %}}
`ScansFailed` đếm số lần Lambda lỗi, tính cả retry. Muốn biết kết quả thật của từng scan, xem biểu đồ Step Functions trên cùng dashboard.
{{% /notice %}}
