---
title: "Demo & Ảnh AWS Console"
date: 2026-12-16
weight: 7
chapter: false
pre: " <b> 5.7. </b> "
---

#### Video demo

{{< youtube 9Z3VbvDi7l0 >}}

Nếu trình phát không tải được, xem trên YouTube: <https://youtu.be/9Z3VbvDi7l0>.

#### Chạy cả sáu kịch bản

```powershell
python scripts/run_demo_scenarios.py --profile tv5
```

| # | Kịch bản | Kết quả trên AWS |
|---|---|---|
| 1 | Candidate hợp lệ dưới `reports/old/` | `RECOMMEND` STANDARD_IA |
| 2 | Object nhỏ (4 KB, dưới 128 KiB) | `REJECT` |
| 3 | Object Lock / Legal Hold (`archive/legal.zip`) | `ESCALATE` |
| 4 | Xung đột lifecycle (Standard-IA 30 ngày vs Glacier 10 ngày) | `ESCALATE` kèm `TRANSITION_CONFLICT` |
| 5 | Inventory cũ hơn 48 giờ | `STALE` → báo cáo stale |
| 6 | An toàn production và email | Source bucket không đổi, không ghi lifecycle rule, SNS gửi thành công |

#### Ảnh AWS Console

Execution graph của Step Functions, nhánh `RECOMMEND`:

![Graph RECOMMEND](/images/5-Workshop/5.7-Demo-Evidence/part3-sfn-recommend-graph.jpg)

Execution graph của Step Functions, nhánh `ESCALATE` và `STALE`:

![Graph ESCALATE và STALE](/images/5-Workshop/5.7-Demo-Evidence/part3-sfn-escalate-stale-graph.jpg)

Report được ghi vào Report bucket dưới `reports/<scan_id>/`:

![Report bucket](/images/5-Workshop/5.7-Demo-Evidence/part3-s3-report-bucket.jpg)

Email nhận từ Amazon SNS (có rủi ro và `Approval: REQUIRED`):

![Email SNS](/images/5-Workshop/5.7-Demo-Evidence/part3-sns-email-received.jpg)

CloudWatch Logs của Lambda Bedrock Advisor:

![Log Bedrock](/images/5-Workshop/5.7-Demo-Evidence/part3-cloudwatch-bedrock-logs.jpg)

Dashboard CloudWatch `S3DataLifecycleAdvisor` sau lần chạy demo (5 scan bắt đầu và thành công, 1 inventory cũ, 11 đề xuất được tạo):

![Dashboard CloudWatch](/images/5-Workshop/5.7-Demo-Evidence/cloudwatch-dashboard.png)

#### Chứng minh không có gì bị xóa

Sau khi chạy, script kiểm tra source bucket vẫn còn đúng các object cũ và vẫn chưa có lifecycle configuration. Advisor chỉ ghi vào `ReportBucket/reports/`.
