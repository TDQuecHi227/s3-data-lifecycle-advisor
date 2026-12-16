import aws_cdk as cdk
from aws_cdk.assertions import Template

from lifecycle_advisor.observability import METRIC_NAMES
from observability_stack import DASHBOARD_NAME, ObservabilityStack


def test_dashboard_exists_and_covers_all_metrics():
    template = Template.from_stack(ObservabilityStack(cdk.App(), "Obs"))
    template.has_resource_properties("AWS::CloudWatch::Dashboard", {"DashboardName": DASHBOARD_NAME})
    body = str(template.to_json())
    for name in METRIC_NAMES:
        assert name in body, f"{name} missing from dashboard"
