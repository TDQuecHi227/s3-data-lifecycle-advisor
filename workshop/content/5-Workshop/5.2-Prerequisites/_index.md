---
title: "Prerequisites"
date: 2026-12-16
weight: 2
chapter: false
pre: " <b> 5.2. </b> "
---

#### Tools

- Python 3.10 or later and `pip`
- Node.js and AWS CDK CLI v2 (`npm install -g aws-cdk`)
- AWS CLI v2 (optional; the scripts use boto3)
- Git

#### AWS account

- A demo account, region `us-east-1`, with CDK bootstrapped (`cdk bootstrap`).
- An IAM user for running the labs. Configure it as a named profile and never put keys in code or in this report:

```powershell
aws configure --profile tv5
aws sts get-caller-identity --profile tv5
```

- Access to an Amazon Bedrock model or inference profile (this project uses `global.amazon.ergo-1.0`).
- An email address for the SNS subscription (confirm the subscription mail).

#### Install the project

```powershell
git clone https://github.com/TDQuecHi227/s3-data-lifecycle-advisor.git
cd s3-data-lifecycle-advisor
python -m pip install -r requirements-dev.txt -r infrastructure/requirements.txt pyarrow
python -m pytest -q
```

{{% notice warning %}}
Replace every account ID, bucket suffix and key in your own run. Never commit access keys or credential CSV files.
{{% /notice %}}
