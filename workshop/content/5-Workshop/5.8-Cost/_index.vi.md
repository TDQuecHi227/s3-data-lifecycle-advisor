---
title: "Ước tính & Tối ưu chi phí"
date: 2026-12-16
weight: 8
chapter: false
pre: " <b> 5.8. </b> "
---

#### Ước tính

Nguồn: [AWS Pricing Calculator (`us-east-1`)](https://calculator.aws/#/estimate?id=01a72a395b70f2b5198ba5046a89a0dafbb3db3b), khoảng 100 lần quét mỗi tháng. Đây là cùng một bản ước tính với Proposal.

| Dịch vụ | Mức dùng hàng tháng | USD / tháng |
|---|---|---:|
| Amazon S3 (4 bucket) | 10 GB Standard, 1.000 PUT/LIST, 5.000 GET | 0.24 |
| Amazon Athena | 100 truy vấn, khoảng 1 GB quét (Parquet) | 0.00 |
| AWS Lambda | 1.000 request, 256 MB, 2 giây | 0.00 (Free Tier) |
| AWS Step Functions | 1.200 transition | 0.00 (Free Tier) |
| Amazon Bedrock | khoảng 1.000 token đầu vào + 500 token đầu ra mỗi lần quét | 0.32 |
| Amazon SNS | 100 email thông báo | 0.00 |
| **Tổng** | Chi phí ban đầu $0.00 | **0.56 (12 tháng: 6.72)** |

{{% notice note %}}
`Ergo-1.0` chưa có trong Pricing Calculator tại thời điểm lập ước tính, nên dùng một model text Amazon Nova làm mốc giá token. Custom metric và dashboard CloudWatch chưa nằm trong bản ước tính này; xem ghi chú bên dưới.
{{% /notice %}}

#### Biện pháp tối ưu đã có trong thiết kế

1. **Inventory dạng Parquet + lọc `WHERE` chọn lọc** giữ lượng dữ liệu Athena quét ở mức khoảng 1 GB mỗi tháng. Truy vấn không dùng `SELECT *`.
2. **Tự xóa sau 30 ngày** trên `InventoryBucket` và `QueryResultsBucket`, dữ liệu phân tích không tích tụ.
3. **Chỉ gửi bản tóm tắt cho Bedrock:** vài trăm token JSON tổng hợp mỗi lần quét, `temperature=0.0`, không bao giờ gửi CSV thô.
4. **Storage Class Analysis có phạm vi** theo prefix (`reports/`) và tag (`data-class=archive`) thay vì cả bucket.
5. **Serverless trả theo mức dùng:** không có tài nguyên chạy nhàn rỗi; lịch quét hằng tuần tắt mặc định (`ScheduleState=DISABLED`) cho tới khi bạn bật.
6. **Cắt ngắn khi inventory cũ:** một lần chạy `STALE` bỏ qua hoàn toàn Athena và Bedrock.

#### Thực hành tốt bổ sung

- Đặt cảnh báo **AWS Budgets** (ví dụ 5 USD mỗi tháng) cho tài khoản demo.
- Đặt thời gian lưu CloudWatch Logs (Step Functions dùng hai tuần), không giữ log debug vô thời hạn.
- Chạy [dọn dẹp](../5.9-cleanup/) sau demo; mọi bucket đều được giữ lại theo thiết kế và vẫn tốn phí lưu trữ cho tới khi được làm rỗng.
- Custom metric tính phí theo từng metric sau mức miễn phí. 10 metric của advisor không dùng dimension nên số lượng metric thấp.

#### Vì sao đáng giá

Advisor tốn dưới một đô la mỗi tháng. Chỉ cần một đề xuất đúng trên bucket cỡ terabyte, ví dụ chuyển dữ liệu ít dùng từ `STANDARD` sang `STANDARD_IA`, đã tiết kiệm nhiều hơn rất nhiều.
