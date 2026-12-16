import sys
from pathlib import Path

from botocore.exceptions import ClientError

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import cleanup  # noqa: E402


class FakePaginator:
    def __init__(self, pages):
        self.pages = pages

    def paginate(self, Bucket):
        return iter(self.pages)


class FakeS3:
    def __init__(self, pages):
        self.pages = pages
        self.deleted: list[int] = []

    def get_paginator(self, name):
        assert name == "list_object_versions"
        return FakePaginator(self.pages)

    def delete_objects(self, Bucket, Delete):
        self.deleted.append(len(Delete["Objects"]))
        return {}


def _page(n_versions, n_markers=0):
    return {
        "Versions": [{"Key": f"k{i}", "VersionId": f"v{i}"} for i in range(n_versions)],
        "DeleteMarkers": [{"Key": f"m{i}", "VersionId": f"d{i}"} for i in range(n_markers)],
    }


def test_dry_run_deletes_nothing():
    s3 = FakeS3([_page(5, 2)])
    run = cleanup.Runner(execute=False, log=lambda m: None)
    assert cleanup.empty_bucket(s3, "b", run) == 7
    assert s3.deleted == []


def test_execute_deletes_versions_and_markers_in_batches_of_1000():
    s3 = FakeS3([_page(1500, 100)])
    run = cleanup.Runner(execute=True, log=lambda m: None)
    assert cleanup.empty_bucket(s3, "b", run) == 1600
    assert s3.deleted == [1000, 600]


def test_object_lock_errors_are_reported_not_hidden():
    class LockedS3(FakeS3):
        def delete_objects(self, Bucket, Delete):
            return {"Errors": [{"Key": "archive/legal.zip", "Code": "AccessDenied", "Message": "locked"}]}

    run = cleanup.Runner(execute=True, log=lambda m: None)
    cleanup.empty_bucket(LockedS3([_page(1)]), "b", run)
    assert any("archive/legal.zip" in e for e in run.errors)


def test_missing_resource_is_not_an_error():
    def boom():
        raise ClientError({"Error": {"Code": "ResourceNotFoundException"}}, "Op")

    run = cleanup.Runner(execute=True, log=lambda m: None)
    run.act("delete thing", boom)
    assert run.errors == [] and run.skipped == 1


def test_real_failure_is_collected():
    def boom():
        raise ClientError({"Error": {"Code": "AccessDenied"}}, "Op")

    run = cleanup.Runner(execute=True, log=lambda m: None)
    run.act("delete thing", boom)
    assert len(run.errors) == 1


def test_only_known_project_buckets_by_default():
    assert len(cleanup.BUCKETS) == 4
    assert all(b.startswith("storagestack-") for b in cleanup.BUCKETS)
