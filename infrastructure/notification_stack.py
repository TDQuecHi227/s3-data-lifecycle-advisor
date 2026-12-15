"""TV4 NotificationStack: Amazon SNS Topic s3-lifecycle-advisor and optional email subscription."""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk import (
    CfnCondition,
    CfnOutput,
    CfnParameter,
    Fn,
    aws_iam as iam,
    aws_sns as sns,
)
from constructs import Construct


class NotificationStack(cdk.Stack):
    """Amazon SNS notification topic for human-in-the-loop lifecycle review."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        operator_email_param = CfnParameter(
            self,
            "OperatorEmail",
            type="String",
            default="",
            description=(
                "Optional operator email address to subscribe to the s3-lifecycle-advisor SNS topic. "
                "Confirm the subscription link sent by AWS SNS."
            ),
        )

        self.topic = sns.Topic(
            self,
            "LifecycleAdvisorTopic",
            topic_name="s3-lifecycle-advisor",
            display_name="S3 Data Lifecycle Advisor",
            enforce_ssl=True,
        )

        self.topic.add_to_resource_policy(
            iam.PolicyStatement(
                sid="DenyInsecureTransportOnSns",
                effect=iam.Effect.DENY,
                principals=[iam.AnyPrincipal()],
                actions=["sns:Publish"],
                resources=[self.topic.topic_arn],
                conditions={"Bool": {"aws:SecureTransport": "false"}},
            )
        )

        has_email_condition = CfnCondition(
            self,
            "HasOperatorEmail",
            expression=Fn.condition_not(Fn.condition_equals(operator_email_param.value_as_string, "")),
        )

        email_subscription = sns.CfnSubscription(
            self,
            "OperatorEmailSubscription",
            topic_arn=self.topic.topic_arn,
            protocol="email",
            endpoint=operator_email_param.value_as_string,
        )
        email_subscription.cfn_options.condition = has_email_condition

        CfnOutput(self, "AdvisorSnsTopicArn", value=self.topic.topic_arn)
        CfnOutput(self, "AdvisorSnsTopicName", value=self.topic.topic_name)
