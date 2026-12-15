"""TV4 WorkflowStack: Bedrock/Rule/Report Lambdas, Step Functions State Machine, and EventBridge Scheduler."""

from __future__ import annotations

import json
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import (
    Aws,
    CfnOutput,
    CfnParameter,
    Duration,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_scheduler as scheduler,
    aws_sns as sns,
    aws_stepfunctions as sfn,
)
from constructs import Construct

from notification_stack import NotificationStack

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
ASL_PATH = REPO_ROOT / "workflows" / "lifecycle-advisor.asl.json"

DEFAULT_SOURCE_BUCKET = "storagestack-sourcebucketddd2130a-jwlvtkenmno2"
DEFAULT_INVENTORY_BUCKET = "storagestack-inventorybucketa869b8cb-avjp9csg1wtb"
DEFAULT_QUERY_RESULTS_BUCKET = "storagestack-queryresultsbucketa33a3e24-erkccdblo22b"
DEFAULT_REPORT_BUCKET = "storagestack-reportbucket577f0fcd-lqpkwhavoozh"
DEFAULT_LIFECYCLE_READER_ROLE_ARN = (
    "arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorLifecycleReader"
)
DEFAULT_BEDROCK_ADVISOR_ROLE_ARN = (
    "arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorBedrockAdvisor"
)
DEFAULT_BEDROCK_MODEL_ID = "global.amazon.ergo-1.0"
DEFAULT_BEDROCK_REGION = "us-west-1"


class WorkflowStack(cdk.Stack):
    """TV4 AI & Workflow Stack: 5 downstream Lambdas, Step Functions pipeline, and EventBridge Scheduler."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        notification: NotificationStack | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        source_bucket_param = CfnParameter(
            self,
            "SourceBucketName",
            type="String",
            default=DEFAULT_SOURCE_BUCKET,
            description="Existing SourceBucket name from StorageStack.",
        )
        inventory_bucket_param = CfnParameter(
            self,
            "InventoryBucketName",
            type="String",
            default=DEFAULT_INVENTORY_BUCKET,
            description="Existing InventoryBucket name from StorageStack.",
        )
        query_results_bucket_param = CfnParameter(
            self,
            "QueryResultsBucketName",
            type="String",
            default=DEFAULT_QUERY_RESULTS_BUCKET,
            description="Existing QueryResultsBucket name from StorageStack.",
        )
        report_bucket_param = CfnParameter(
            self,
            "ReportBucketName",
            type="String",
            default=DEFAULT_REPORT_BUCKET,
            description="Existing ReportBucket name from StorageStack.",
        )
        lifecycle_reader_role_param = CfnParameter(
            self,
            "LifecycleReaderRoleArn",
            type="String",
            default=DEFAULT_LIFECYCLE_READER_ROLE_ARN,
            description="Existing LifecycleReader IAM Role ARN from IamStack (immutable).",
        )
        bedrock_advisor_role_param = CfnParameter(
            self,
            "BedrockAdvisorRoleArn",
            type="String",
            default=DEFAULT_BEDROCK_ADVISOR_ROLE_ARN,
            description=(
                "Existing BedrockAdvisor IAM Role ARN from IamStack (shared by bedrock_advisor and "
                "generate_report Lambdas to satisfy ReportBucketPolicy)."
            ),
        )
        bedrock_model_id_param = CfnParameter(
            self,
            "BedrockModelId",
            type="String",
            default=DEFAULT_BEDROCK_MODEL_ID,
            description="Amazon Bedrock model ID or inference profile ID invoked via Converse API.",
        )
        bedrock_region_param = CfnParameter(
            self,
            "BedrockRegion",
            type="String",
            default=DEFAULT_BEDROCK_REGION,
            description=(
                "AWS region for Bedrock Converse invocation (matches IamStack BedrockModelArn region)."
            ),
        )
        schedule_state_param = CfnParameter(
            self,
            "ScheduleState",
            type="String",
            default="DISABLED",
            allowed_values=["ENABLED", "DISABLED"],
            description="Whether the weekly EventBridge Scheduler trigger is ENABLED or DISABLED.",
        )

        if notification is not None:
            sns_topic_arn = notification.topic.topic_arn
            sns_topic = notification.topic
        else:
            sns_topic_arn = (
                f"arn:{Aws.PARTITION}:sns:{Aws.REGION}:{Aws.ACCOUNT_ID}:s3-lifecycle-advisor"
            )
            sns_topic = sns.Topic.from_topic_arn(
                self, "ImportedAdvisorSnsTopic", topic_arn=sns_topic_arn
            )

        # Import existing least-privilege IAM roles from IamStack without modifying them
        lifecycle_reader_role = iam.Role.from_role_arn(
            self,
            "ImportedLifecycleReaderRole",
            role_arn=lifecycle_reader_role_param.value_as_string,
            mutable=False,
        )
        bedrock_advisor_role = iam.Role.from_role_arn(
            self,
            "ImportedBedrockAdvisorRole",
            role_arn=bedrock_advisor_role_param.value_as_string,
            mutable=False,
        )

        # Import TV2's 4 upstream Lambdas from AnalyticsStack by deterministic function name
        validate_input_arn = (
            f"arn:{Aws.PARTITION}:lambda:{Aws.REGION}:{Aws.ACCOUNT_ID}"
            ":function:s3-lifecycle-advisor-validate-input"
        )
        check_freshness_arn = (
            f"arn:{Aws.PARTITION}:lambda:{Aws.REGION}:{Aws.ACCOUNT_ID}"
            ":function:s3-lifecycle-advisor-check-freshness"
        )
        run_athena_queries_arn = (
            f"arn:{Aws.PARTITION}:lambda:{Aws.REGION}:{Aws.ACCOUNT_ID}"
            ":function:s3-lifecycle-advisor-run-athena-queries"
        )
        read_lifecycle_config_arn = (
            f"arn:{Aws.PARTITION}:lambda:{Aws.REGION}:{Aws.ACCOUNT_ID}"
            ":function:s3-lifecycle-advisor-read-lifecycle-config"
        )

        lambda_code = lambda_.Code.from_asset(str(SRC_DIR))
        common_env = {
            "ALLOWED_BUCKETS": source_bucket_param.value_as_string,
            "SOURCE_BUCKET_NAME": source_bucket_param.value_as_string,
            "INVENTORY_BUCKET_NAME": inventory_bucket_param.value_as_string,
            "QUERY_RESULTS_BUCKET_NAME": query_results_bucket_param.value_as_string,
            "REPORT_BUCKET": report_bucket_param.value_as_string,
            "REPORT_BUCKET_NAME": report_bucket_param.value_as_string,
            "BEDROCK_MODEL_ID": bedrock_model_id_param.value_as_string,
            "BEDROCK_REGION": bedrock_region_param.value_as_string,
            "BEDROCK_FALLBACK_ON_ACCOUNT_BLOCK": "true",
            "SNS_TOPIC_ARN": sns_topic_arn,
            "FRESHNESS_THRESHOLD_HOURS": "48",
        }

        self.normalize_evidence_fn = lambda_.Function(
            self,
            "NormalizeEvidenceFunction",
            function_name="s3-lifecycle-advisor-normalize-evidence",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.normalize_evidence.handler",
            code=lambda_code,
            role=lifecycle_reader_role,
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
        )

        self.evaluate_rules_fn = lambda_.Function(
            self,
            "EvaluateRulesFunction",
            function_name="s3-lifecycle-advisor-evaluate-rules",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.evaluate_rules.handler",
            code=lambda_code,
            role=lifecycle_reader_role,
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
        )

        # IMPORTANT (TV4 requirement): Share BedrockAdvisorRole across bedrock_advisor AND
        # generate_report so ReportBucketPolicy allows s3:PutObject on ReportBucket/reports/*.
        self.bedrock_advisor_fn = lambda_.Function(
            self,
            "BedrockAdvisorFunction",
            function_name="s3-lifecycle-advisor-bedrock-advisor",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.bedrock_advisor.handler",
            code=lambda_code,
            role=bedrock_advisor_role,
            timeout=Duration.seconds(90),
            memory_size=256,
            environment=common_env,
        )

        self.validate_advisor_output_fn = lambda_.Function(
            self,
            "ValidateAdvisorOutputFunction",
            function_name="s3-lifecycle-advisor-validate-advisor-output",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.validate_advisor_output.handler",
            code=lambda_code,
            role=lifecycle_reader_role,
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
        )

        self.generate_report_fn = lambda_.Function(
            self,
            "GenerateReportFunction",
            function_name="s3-lifecycle-advisor-generate-report",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.generate_report.handler",
            code=lambda_code,
            role=bedrock_advisor_role,
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
        )

        # Least-privilege execution role for Step Functions orchestrator
        sfn_log_group = logs.LogGroup(
            self,
            "StateMachineLogGroup",
            log_group_name="/aws/vendedlogs/states/s3-data-lifecycle-advisor",
            retention=logs.RetentionDays.TWO_WEEKS,
            removal_policy=cdk.RemovalPolicy.DESTROY,
        )

        state_machine_role = iam.Role(
            self,
            "LifecycleAdvisorStateMachineRole",
            assumed_by=iam.ServicePrincipal("states.amazonaws.com"),
            description="Least-privilege Step Functions role to invoke advisor Lambdas and publish SNS notifications.",
        )
        state_machine_role.add_to_policy(
            iam.PolicyStatement(
                sid="InvokeAdvisorPipelineLambdas",
                actions=["lambda:InvokeFunction"],
                resources=[
                    validate_input_arn,
                    f"{validate_input_arn}:*",
                    check_freshness_arn,
                    f"{check_freshness_arn}:*",
                    run_athena_queries_arn,
                    f"{run_athena_queries_arn}:*",
                    read_lifecycle_config_arn,
                    f"{read_lifecycle_config_arn}:*",
                    self.normalize_evidence_fn.function_arn,
                    f"{self.normalize_evidence_fn.function_arn}:*",
                    self.evaluate_rules_fn.function_arn,
                    f"{self.evaluate_rules_fn.function_arn}:*",
                    self.bedrock_advisor_fn.function_arn,
                    f"{self.bedrock_advisor_fn.function_arn}:*",
                    self.validate_advisor_output_fn.function_arn,
                    f"{self.validate_advisor_output_fn.function_arn}:*",
                    self.generate_report_fn.function_arn,
                    f"{self.generate_report_fn.function_arn}:*",
                ],
            )
        )
        sns_topic.grant_publish(state_machine_role)

        self.state_machine = sfn.StateMachine(
            self,
            "LifecycleAdvisorStateMachine",
            state_machine_name="s3-data-lifecycle-advisor",
            definition_body=sfn.DefinitionBody.from_file(str(ASL_PATH)),
            definition_substitutions={
                "ValidateInputLambdaArn": validate_input_arn,
                "CheckFreshnessLambdaArn": check_freshness_arn,
                "RunAthenaQueriesLambdaArn": run_athena_queries_arn,
                "ReadLifecycleConfigLambdaArn": read_lifecycle_config_arn,
                "NormalizeEvidenceLambdaArn": self.normalize_evidence_fn.function_arn,
                "EvaluateRulesLambdaArn": self.evaluate_rules_fn.function_arn,
                "BedrockAdvisorLambdaArn": self.bedrock_advisor_fn.function_arn,
                "ValidateAdvisorOutputLambdaArn": self.validate_advisor_output_fn.function_arn,
                "GenerateReportLambdaArn": self.generate_report_fn.function_arn,
                "AdvisorSnsTopicArn": sns_topic_arn,
            },
            role=state_machine_role,
            timeout=Duration.minutes(10),
            logs=sfn.LogOptions(
                destination=sfn_log_group,
                level=sfn.LogLevel.ERROR,
                include_execution_data=False,
            ),
        )

        # Optional weekly EventBridge Scheduler (DISABLED by default for cost hygiene during demo)
        scheduler_role = iam.Role(
            self,
            "WeeklyScanSchedulerRole",
            assumed_by=iam.ServicePrincipal("scheduler.amazonaws.com"),
            description="Allow EventBridge Scheduler to trigger S3 Data Lifecycle Advisor State Machine.",
        )
        scheduler_role.add_to_policy(
            iam.PolicyStatement(
                actions=["states:StartExecution"],
                resources=[self.state_machine.state_machine_arn],
            )
        )

        self.weekly_schedule = scheduler.CfnSchedule(
            self,
            "WeeklyLifecycleScanSchedule",
            name="s3-lifecycle-advisor-weekly-scan",
            description="Weekly scheduled S3 Data Lifecycle Advisor scan (read-only recommendation workflow).",
            flexible_time_window=scheduler.CfnSchedule.FlexibleTimeWindowProperty(mode="OFF"),
            schedule_expression="cron(0 2 ? * MON *)",
            state=schedule_state_param.value_as_string,
            target=scheduler.CfnSchedule.TargetProperty(
                arn=self.state_machine.state_machine_arn,
                role_arn=scheduler_role.role_arn,
                input=json.dumps(
                    {
                        "bucket_name": source_bucket_param.value_as_string,
                        "inventory_format": "parquet",
                        "dry_run": True,
                        "requested_by": "eventbridge-weekly-scheduler",
                    }
                ),
            ),
        )

        # Outputs
        CfnOutput(self, "StateMachineArn", value=self.state_machine.state_machine_arn)
        CfnOutput(self, "StateMachineName", value=self.state_machine.state_machine_name)
        CfnOutput(self, "NormalizeEvidenceLambdaArn", value=self.normalize_evidence_fn.function_arn)
        CfnOutput(self, "EvaluateRulesLambdaArn", value=self.evaluate_rules_fn.function_arn)
        CfnOutput(self, "BedrockAdvisorLambdaArn", value=self.bedrock_advisor_fn.function_arn)
        CfnOutput(
            self,
            "ValidateAdvisorOutputLambdaArn",
            value=self.validate_advisor_output_fn.function_arn,
        )
        CfnOutput(self, "GenerateReportLambdaArn", value=self.generate_report_fn.function_arn)
        CfnOutput(self, "WeeklyScheduleName", value="s3-lifecycle-advisor-weekly-scan")
