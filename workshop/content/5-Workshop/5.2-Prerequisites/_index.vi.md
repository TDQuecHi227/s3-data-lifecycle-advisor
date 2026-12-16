---
title: "Điều kiện tiên quyết"
date: 2026-12-16
weight: 2
chapter: false
pre: " <b> 5.2. </b> "
---

#### Công cụ

- Python 3.10 trở lên và `pip`
- Node.js và AWS CDK CLI v2 (`npm install -g aws-cdk`)
- AWS CLI v2 (tùy chọn; các script dùng boto3)
- Git

#### Tài khoản AWS

- Tài khoản demo, region `us-east-1`, đã chạy `cdk bootstrap`.
- Một IAM user để chạy lab. Cấu hình thành named profile, không đưa key vào code hay vào báo cáo:

```powershell
aws configure --profile tv5
aws sts get-caller-identity --profile tv5
```

- Quyền dùng một model hoặc inference profile của Amazon Bedrock (dự án dùng `global.amazon.ergo-1.0`).
- Một địa chỉ email để đăng ký SNS (nhớ xác nhận email đăng ký).

#### Cài đặt dự án

```powershell
git clone https://github.com/TDQuecHi227/s3-data-lifecycle-advisor.git
cd s3-data-lifecycle-advisor
python -m pip install -r requirements-dev.txt -r infrastructure/requirements.txt pyarrow
python -m pytest -q
```

{{% notice warning %}}
Hãy thay mọi account ID, hậu tố bucket và key bằng giá trị của bạn. Không commit access key hay file CSV credentials.
{{% /notice %}}
