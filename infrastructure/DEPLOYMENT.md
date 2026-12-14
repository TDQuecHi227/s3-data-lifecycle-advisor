# Deploy the storage and IAM stacks

## Prerequisites

- Python 3.10 or later
- Node.js and AWS CDK CLI v2
- AWS CLI credentials for the demo account, with permission to deploy CloudFormation, S3, and IAM resources
- An exact Bedrock foundation model or inference profile ARN supported in the deployment region

## Deploy

From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r infrastructure\requirements.txt
npm install --global aws-cdk
aws sts get-caller-identity
cdk bootstrap
cdk deploy --all --parameters IamStack:BedrockModelArn=arn:aws:bedrock:REGION::foundation-model/MODEL_ID
```

Replace `REGION` and `MODEL_ID` with the selected model ARN. `cdk deploy --all`
deploys `StorageStack` before `IamStack` because the IAM stack imports the
storage resources.

After deployment, copy `SourceBucketName` and `InventoryBucketName` from the
CloudFormation outputs and apply the daily Inventory configuration:

```powershell
python infrastructure\configure_inventory.py `
  --source-bucket SOURCE_BUCKET_NAME `
  --inventory-bucket INVENTORY_BUCKET_NAME `
  --region REGION
```

The Inventory configuration is applied after the destination bucket policy
exists, so S3 can validate its delivery permissions.

## Resources and access boundaries

- All buckets have S3-managed encryption and Block Public Access enabled.
- All buckets reject insecure transport. The Report bucket's TLS and write
  restrictions are managed by the IAM stack's single bucket policy.
- SourceBucket has versioning enabled.
- Inventory and query result objects expire after 30 days.
- The Inventory delivery policy is restricted to the account and SourceBucket.
- The Advisor role can invoke only the supplied Bedrock model ARN and write
  objects under `ReportBucket/reports/`.
- The Advisor role, Lifecycle reader role, and Inventory/Analytics reader role
  have no destructive S3 permissions.
- S3 Inventory runs daily in Parquet format and includes size, modification,
  storage class, and Object Lock fields.
- Storage Class Analysis filters SourceBucket objects by both `reports/` and
  `data-class=archive`.

All buckets use `RemovalPolicy.RETAIN`; deleting a stack does not delete bucket
data. Review bucket contents and retention requirements before changing that
policy.
