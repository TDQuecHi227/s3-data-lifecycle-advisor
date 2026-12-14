import aws_cdk as cdk
from aws_cdk import Aws, CfnOutput, Duration, RemovalPolicy, aws_iam as iam, aws_s3 as s3
from constructs import Construct


class StorageStack(cdk.Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        common_bucket_settings = {
            "block_public_access": s3.BlockPublicAccess.BLOCK_ALL,
            "encryption": s3.BucketEncryption.S3_MANAGED,
            "enforce_ssl": True,
            "removal_policy": RemovalPolicy.RETAIN,
        }

        self.inventory_bucket = s3.Bucket(
            self,
            "InventoryBucket",
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="ExpireInventoryReportsAfter30Days",
                    expiration=Duration.days(30),
                    enabled=True,
                )
            ],
            **common_bucket_settings,
        )

        self.source_bucket = s3.Bucket(
            self,
            "SourceBucket",
            versioned=True,
            **common_bucket_settings,
        )

        source_cfn_bucket = self.source_bucket.node.default_child
        assert isinstance(source_cfn_bucket, s3.CfnBucket)
        source_cfn_bucket.add_property_override(
            "AnalyticsConfigurations",
            [
                {
                    "Id": "reports-standard-analysis",
                    "Prefix": "reports/",
                    "StorageClassAnalysis": {
                        "DataExport": {
                            "OutputSchemaVersion": "V_1",
                            "Destination": {
                                "BucketAccountId": Aws.ACCOUNT_ID,
                                "BucketArn": self.inventory_bucket.bucket_arn,
                                "Format": "CSV",
                                "Prefix": "storage-class-analysis/reports",
                            },
                        }
                    },
                },
                {
                    "Id": "archive-tag-analysis",
                    "TagFilters": [{"Key": "data-class", "Value": "archive"}],
                    "StorageClassAnalysis": {
                        "DataExport": {
                            "OutputSchemaVersion": "V_1",
                            "Destination": {
                                "BucketAccountId": Aws.ACCOUNT_ID,
                                "BucketArn": self.inventory_bucket.bucket_arn,
                                "Format": "CSV",
                                "Prefix": "storage-class-analysis/archive",
                            },
                        }
                    },
                },
            ],
        )

        self.inventory_bucket.add_to_resource_policy(
            iam.PolicyStatement(
                sid="AllowS3InventoryAndAnalyticsDeliveryFromSourceBucket",
                effect=iam.Effect.ALLOW,
                principals=[iam.ServicePrincipal("s3.amazonaws.com")],
                actions=["s3:PutObject"],
                resources=[
                    self.inventory_bucket.arn_for_objects("inventory/*"),
                    self.inventory_bucket.arn_for_objects("storage-class-analysis/*"),
                ],
                conditions={
                    "StringEquals": {"aws:SourceAccount": Aws.ACCOUNT_ID},
                    "ArnLike": {"aws:SourceArn": self.source_bucket.bucket_arn},
                },
            )
        )

        self.query_results_bucket = s3.Bucket(
            self,
            "QueryResultsBucket",
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="ExpireQueryResultsAfter30Days",
                    expiration=Duration.days(30),
                    enabled=True,
                )
            ],
            **common_bucket_settings,
        )

        self.report_bucket = s3.Bucket(
            self,
            "ReportBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            removal_policy=RemovalPolicy.RETAIN,
        )

        for logical_name, bucket in (
            ("Source", self.source_bucket),
            ("Inventory", self.inventory_bucket),
            ("QueryResults", self.query_results_bucket),
            ("Report", self.report_bucket),
        ):
            CfnOutput(self, f"{logical_name}BucketName", value=bucket.bucket_name)
            CfnOutput(self, f"{logical_name}BucketArn", value=bucket.bucket_arn)