import aws_cdk as cdk

from storage_stack import StorageStack
from iam_stack import IamStack
from analytics_stack import AnalyticsStack


app = cdk.App()
storage_stack = StorageStack(app, "StorageStack")
IamStack(app, "IamStack", storage=storage_stack)
AnalyticsStack(app, "AnalyticsStack")

app.synth()
