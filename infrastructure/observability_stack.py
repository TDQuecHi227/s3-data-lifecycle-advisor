"""TV5 ObservabilityStack: CloudWatch dashboard over the Advisor's custom (EMF) metrics."""
from __future__ import annotations

import aws_cdk as cdk
from aws_cdk import CfnOutput, Duration, aws_cloudwatch as cw
from constructs import Construct

NAMESPACE = "S3DataLifecycleAdvisor"
DASHBOARD_NAME = "S3DataLifecycleAdvisor"  # scripts/cleanup.py deletes this name
STATE_MACHINE_NAME = "s3-data-lifecycle-advisor"


def _metric(name: str, label: str | None = None, color: str | None = None) -> cw.Metric:
    return cw.Metric(
        namespace=NAMESPACE,
        metric_name=name,
        statistic="Sum",
        period=Duration.hours(1),
        label=label or name,
        color=color,
    )


def _sfn_metric(arn: str, name: str, label: str) -> cw.Metric:
    return cw.Metric(
        namespace="AWS/States",
        metric_name=name,
        dimensions_map={"StateMachineArn": arn},
        statistic="Sum",
        period=Duration.hours(1),
        label=label,
    )


class ObservabilityStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        sm_arn = self.format_arn(
            service="states", resource="stateMachine", resource_name=STATE_MACHINE_NAME,
            arn_format=cdk.ArnFormat.COLON_RESOURCE_NAME,
        )

        def graph(title: str, *metrics: cw.IMetric, width: int = 8) -> cw.GraphWidget:
            return cw.GraphWidget(title=title, left=list(metrics), width=width, height=6, stacked=False)

        def number(title: str, *metrics: cw.IMetric, width: int = 6) -> cw.SingleValueWidget:
            return cw.SingleValueWidget(title=title, metrics=list(metrics), width=width, height=3)

        dashboard = cw.Dashboard(self, "Dashboard", dashboard_name=DASHBOARD_NAME, default_interval=Duration.days(7))
        dashboard.add_widgets(
            cw.TextWidget(
                markdown="# S3 Data Lifecycle Advisor\nRead-only advisor: **no metric here ever implies an automatic "
                         "delete**. Counts are per hour. `ScansFailed` counts failed Lambda attempts "
                         "(retries included); use *Step Functions executions* for true scan-level outcomes.",
                width=24, height=2,
            ),
        )
        dashboard.add_widgets(
            number("Scans started", _metric("ScansStarted")),
            number("Scans succeeded", _metric("ScansSucceeded")),
            number("Scan stage failures", _metric("ScansFailed")),
            number("Stale inventory", _metric("InventoryStaleCount")),
        )
        dashboard.add_widgets(
            graph("Scan outcomes", _metric("ScansStarted"), _metric("ScansSucceeded"), _metric("ScansFailed")),
            graph("Recommendations", _metric("RecommendationsGenerated"), _metric("RecommendationsEscalated")),
            graph("Step Functions executions",
                  _sfn_metric(sm_arn, "ExecutionsSucceeded", "Succeeded"), _sfn_metric(sm_arn, "ExecutionsFailed", "Failed")),
        )
        dashboard.add_widgets(
            graph("Advisor / Bedrock health", _metric("AdvisorSchemaFailures"), _metric("BedrockThrottles"), width=8),
            graph("Athena failures", _metric("AthenaQueryFailures"), width=8),
            graph("Lifecycle conflicts detected", _metric("LifecycleConflictsDetected"), width=8),
        )

        CfnOutput(self, "DashboardName", value=DASHBOARD_NAME)
