"""Least-privilege IAM roles for the S3 Data Lifecycle Advisor."""

import aws_cdk as cdk
from aws_cdk import CfnOutput, aws_iam as iam, aws_s3 as s3
from constructs import Construct

from storage_stack import StorageStack


class IamStack(cdk.Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        storage: StorageStack,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        lifecycle_reader_role = iam.Role(
            self,
            "LifecycleReaderRole",
            role_name="S3DataLifecycleAdvisorLifecycleReader",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            description="Read source bucket lifecycle and protection configuration only.",
        )
        lifecycle_reader_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "s3:GetLifecycleConfiguration",
                    "s3:GetBucketLocation",
                    "s3:GetBucketVersioning",
                    "s3:GetObjectLockConfiguration",
                ],
                resources=[storage.source_bucket.bucket_arn],
            )
        )

        # Athena queries run with the caller's IAM identity. This same-account
        # role can be assumed by a specifically delegated Athena/Glue principal.
        inventory_analytics_reader_role = iam.Role(
            self,
            "InventoryAnalyticsReaderRole",
            role_name="S3DataLifecycleAdvisorInventoryAnalyticsReader",
            assumed_by=iam.AccountPrincipal(self.account),
            description=(
                "Read inventory and Athena query result objects. Grant "
                "sts:AssumeRole to the designated Athena/Glue principal."
            ),
        )
        inventory_analytics_reader_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:ListBucket"],
                resources=[
                    storage.inventory_bucket.bucket_arn,
                    storage.query_results_bucket.bucket_arn,
                ],
            )
        )
        inventory_analytics_reader_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:GetObject"],
                resources=[
                    storage.inventory_bucket.arn_for_objects("*"),
                    storage.query_results_bucket.arn_for_objects("*"),
                ],
            )
        )

        model_arn = cdk.CfnParameter(
            self,
            "BedrockModelArn",
            type="String",
            description=(
                "Exact Amazon Bedrock foundation model or inference profile ARN "
                "that the Advisor Lambda is allowed to invoke."
            ),
            min_length=1,
        )
        bedrock_advisor_role = iam.Role(
            self,
            "BedrockAdvisorRole",
            role_name="S3DataLifecycleAdvisorBedrockAdvisor",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            description="Invoke the selected Bedrock model and write generated reports.",
        )
        bedrock_advisor_role.add_to_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                resources=[model_arn.value_as_string],
            )
        )
        bedrock_advisor_role.add_to_policy(
            iam.PolicyStatement(
                actions=["s3:PutObject"],
                resources=[storage.report_bucket.arn_for_objects("reports/*")],
            )
        )

        # Keep the report bucket's write path restricted to the Advisor Lambda
        # role. The role's identity policy further limits it to reports/*.
        report_bucket_policy = iam.PolicyDocument(
            statements=[
                iam.PolicyStatement(
                    sid="AllowAdvisorLambdaToWriteReports",
                    effect=iam.Effect.ALLOW,
                    principals=[iam.ArnPrincipal(bedrock_advisor_role.role_arn)],
                    actions=["s3:PutObject"],
                    resources=[storage.report_bucket.arn_for_objects("reports/*")],
                ),
                iam.PolicyStatement(
                    sid="DenyReportWritesFromOtherPrincipals",
                    effect=iam.Effect.DENY,
                    principals=[iam.AnyPrincipal()],
                    actions=["s3:PutObject"],
                    resources=[storage.report_bucket.arn_for_objects("*")],
                    conditions={
                        "ArnNotEquals": {
                            "aws:PrincipalArn": bedrock_advisor_role.role_arn
                        }
                    },
                ),
                iam.PolicyStatement(
                    sid="DenyInsecureTransport",
                    effect=iam.Effect.DENY,
                    principals=[iam.AnyPrincipal()],
                    actions=["s3:*"],
                    resources=[
                        storage.report_bucket.bucket_arn,
                        storage.report_bucket.arn_for_objects("*"),
                    ],
                    conditions={"Bool": {"aws:SecureTransport": "false"}},
                ),
            ]
        )
        s3.CfnBucketPolicy(
            self,
            "ReportBucketPolicy",
            bucket=storage.report_bucket.bucket_name,
            policy_document=report_bucket_policy.to_json(),
        )

        for output_id, role in (
            ("LifecycleReaderRoleArn", lifecycle_reader_role),
            ("InventoryAnalyticsReaderRoleArn", inventory_analytics_reader_role),
            ("BedrockAdvisorRoleArn", bedrock_advisor_role),
        ):
            CfnOutput(self, output_id, value=role.role_arn)
