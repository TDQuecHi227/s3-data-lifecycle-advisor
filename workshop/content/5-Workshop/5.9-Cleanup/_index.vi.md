---
title: "Dọn dẹp tài nguyên"
date: 2026-12-16
weight: 9
chapter: false
pre: " <b> 5.9. </b> "
---

Mọi bucket của dự án dùng `RemovalPolicy.RETAIN` và source bucket bật versioning, nên chỉ xóa stack thì dữ liệu (và chi phí) vẫn còn. Hãy dùng script dọn dẹp; script **mặc định chỉ chạy thử (dry-run)**.

#### 1. Xem trước

```powershell
python scripts/cleanup.py --profile tv5
```

#### 2. Xóa thật

```powershell
python scripts/cleanup.py --profile tv5 --execute
```

Script chờ 5 giây rồi lần lượt:

1. Dừng các execution Step Functions đang chạy.
2. Làm rỗng bốn bucket, gồm mọi version và delete marker của object.
3. Xóa các CloudFormation stack theo thứ tự ngược: Observability, Workflow, Notification, Analytics, IAM, Storage.
4. Quét các tài nguyên tạo bằng tay trong lúc lab: hàm Lambda, state machine, schedule, SNS topic, Glue database và bảng, Athena workgroup, IAM role.
5. Xóa các bucket đã rỗng, các log group CloudWatch và dashboard.

Tùy chọn: `--kms-key-id <id>` lên lịch xóa KMS key (7 ngày), `--include-bootstrap` xóa luôn stack bootstrap của CDK.

#### An toàn

- Script từ chối chạy ở account khác account của dự án, trừ khi bạn truyền `--allow-other-account`.
- Script chỉ động tới bốn bucket của dự án (hoặc bucket bạn truyền bằng `--bucket`).
- Object bị Object Lock hoặc Legal Hold bảo vệ không xóa được; script liệt kê từng key lỗi ở cuối thay vì che giấu.

#### 3. Kiểm tra lại

```powershell
aws s3 ls --profile tv5
aws cloudformation list-stacks --profile tv5 --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE
```

Hai danh sách này không được còn tài nguyên của dự án. Cuối cùng, kiểm tra trang Billing vào ngày hôm sau.
