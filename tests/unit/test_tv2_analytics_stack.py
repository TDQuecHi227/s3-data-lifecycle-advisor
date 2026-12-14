"""CDK synthesis test for TV2 AnalyticsStack."""

from __future__ import annotations

import aws_cdk as cdk
from aws_cdk.assertions import Template

from analytics_stack import AnalyticsStack


def test_analytics_stack_synthesizes_glue_athena_and_four_lambdas() -> None:
    app = cdk.App()
    stack = AnalyticsStack(app, "TestAnalyticsStack")
    template = Template.from_stack(stack)

    template.resource_count_is("AWS::Glue::Database", 1)
    template.resource_count_is("AWS::Glue::Table", 3)
    template.resource_count_is("AWS::Athena::WorkGroup", 1)
    template.resource_count_is("AWS::Lambda::Function", 4)
    template.has_resource_properties(
        "AWS::Athena::WorkGroup",
        {
            "Name": "s3-lifecycle-advisor-workgroup",
            "WorkGroupConfiguration": {
                "EnforceWorkGroupConfiguration": True,
                "ResultConfiguration": {
                    "EncryptionConfiguration": {"EncryptionOption": "SSE_S3"}
                },
            },
        },
    )
