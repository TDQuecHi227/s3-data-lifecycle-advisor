import aws_cdk as cdk

from analytics_stack import AnalyticsStack
from iam_stack import IamStack
from notification_stack import NotificationStack
from observability_stack import ObservabilityStack
from storage_stack import StorageStack
from workflow_stack import WorkflowStack


app = cdk.App()
storage_stack = StorageStack(app, "StorageStack")
IamStack(app, "IamStack", storage=storage_stack)
AnalyticsStack(app, "AnalyticsStack")
notification_stack = NotificationStack(app, "NotificationStack")
WorkflowStack(app, "WorkflowStack", notification=notification_stack)
ObservabilityStack(app, "ObservabilityStack")

app.synth()
