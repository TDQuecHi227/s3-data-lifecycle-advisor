import aws_cdk as cdk
from aws_cdk.assertions import Template

from iam_stack import IamStack
from storage_stack import StorageStack

DESTRUCTIVE = {"s3:DeleteObject", "s3:DeleteObjectVersion", "s3:PutBucketLifecycleConfiguration",
               "s3:PutObjectRetention", "s3:BypassGovernanceRetention", "s3:PutObject"}


def _policies():
    app = cdk.App()
    storage = StorageStack(app, "S")
    iam_stack = IamStack(app, "I", storage=storage)
    return Template.from_stack(iam_stack).find_resources("AWS::IAM::Policy")


def test_fixture_read_grant_is_read_only_and_scoped():
    stmts = [st for p in _policies().values() for st in p["Properties"]["PolicyDocument"]["Statement"]
             if st.get("Sid") == "ReadLifecycleFixturesOnly"]
    assert len(stmts) == 1
    assert stmts[0]["Action"] == "s3:GetObject"
    assert "fixtures/lifecycle/*" in str(stmts[0]["Resource"])


def test_no_destructive_actions_for_lifecycle_reader():
    for p in _policies().values():
        for st in p["Properties"]["PolicyDocument"]["Statement"]:
            acts = st["Action"] if isinstance(st["Action"], list) else [st["Action"]]
            if st.get("Sid") == "ReadLifecycleFixturesOnly" or "Lifecycle" in str(p["Properties"].get("Roles")):
                assert not (set(acts) & DESTRUCTIVE), acts
