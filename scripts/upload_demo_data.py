#!/usr/bin/env python3
"""Upload demo objects to SourceBucket and analytics fixtures to InventoryBucket.

Default values match the deployed StorageStack resources in us-east-1.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import boto3

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "fixtures"

DEFAULT_REGION = "us-east-1"
DEFAULT_SOURCE_BUCKET = "storagestack-sourcebucketddd2130a-jwlvtkenmno2"
DEFAULT_INVENTORY_BUCKET = "storagestack-inventorybucketa869b8cb-avjp9csg1wtb"


def upload_demo_source_objects(s3_client: object, source_bucket: str) -> None:
    """Upload demo objects to SourceBucket, including multiple versions for noncurrent testing."""
    demo_objects: list[tuple[str, bytes, str, dict[str, str]]] = [
        (
            "reports/old/report-001.parquet",
            b"PAR1" + (b"R" * 140_000) + b"PAR1",
            "application/octet-stream",
            {"data-class": "reports"},
        ),
        (
            "reports/old/report-002.parquet",
            b"PAR1" + (b"Q" * 160_000) + b"PAR1",
            "application/octet-stream",
            {"data-class": "reports"},
        ),
        (
            "tmp/test-001.json",
            json.dumps({"sample": "small-object", "bytes": "lt-128kb"}).encode("utf-8"),
            "application/json",
            {"data-class": "tmp"},
        ),
        (
            "archive/compliance.zip",
            b"PK\x03\x04" + (b"A" * 150_000),
            "application/zip",
            {"data-class": "archive"},
        ),
    ]

    for key, body, content_type, tags in demo_objects:
        tagging = "&".join(f"{k}={v}" for k, v in tags.items())
        s3_client.put_object(
            Bucket=source_bucket,
            Key=key,
            Body=body,
            ContentType=content_type,
            Tagging=tagging,
        )
        print(f"Uploaded demo object: s3://{source_bucket}/{key} ({len(body)} bytes)")

    # Upload 7 versions of logs/old/app.log so SourceBucket (versioning enabled) has > 5 noncurrent versions
    for version_idx in range(1, 8):
        log_payload = (
            f"2026-10-{version_idx:02d}T08:00:00Z INFO version={version_idx} "
            f"service=lifecycle-advisor demo=noncurrent-versions\n"
        ).encode("utf-8") * 500
        response = s3_client.put_object(
            Bucket=source_bucket,
            Key="logs/old/app.log",
            Body=log_payload,
            ContentType="text/plain",
            Tagging="data-class=logs",
        )
        print(
            f"Uploaded logs/old/app.log version {version_idx}/7 "
            f"(VersionId={response.get('VersionId', 'n/a')})"
        )


def upload_fixtures(s3_client: object, inventory_bucket: str) -> None:
    """Upload fixtures to separated prefixes in InventoryBucket for Glue/Athena tables."""
    fixture_uploads = [
        (FIXTURES_DIR / "inventory.csv", "fixtures/inventory-csv/inventory.csv", "text/csv"),
        (
            FIXTURES_DIR / "inventory.parquet",
            "fixtures/inventory-parquet/inventory.parquet",
            "application/octet-stream",
        ),
        (
            FIXTURES_DIR / "storage-class-analysis.csv",
            "fixtures/storage-class-analysis/storage-class-analysis.csv",
            "text/csv",
        ),
        (
            FIXTURES_DIR / "lifecycle-existing.json",
            "fixtures/lifecycle/lifecycle-existing.json",
            "application/json",
        ),
        (
            FIXTURES_DIR / "lifecycle-conflict.json",
            "fixtures/lifecycle/lifecycle-conflict.json",
            "application/json",
        ),
    ]

    for local_path, s3_key, content_type in fixture_uploads:
        if not local_path.exists():
            raise FileNotFoundError(
                f"Missing fixture file {local_path}. Run scripts/generate_fixtures.py first."
            )
        s3_client.upload_file(
            str(local_path),
            inventory_bucket,
            s3_key,
            ExtraArgs={"ContentType": content_type},
        )
        print(f"Uploaded fixture: {local_path.name} -> s3://{inventory_bucket}/{s3_key}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--source-bucket", default=DEFAULT_SOURCE_BUCKET)
    parser.add_argument("--inventory-bucket", default=DEFAULT_INVENTORY_BUCKET)
    parser.add_argument("--profile", help="Optional AWS CLI profile name")
    parser.add_argument("--skip-source", action="store_true", help="Skip uploading SourceBucket demo objects")
    parser.add_argument("--skip-fixtures", action="store_true", help="Skip uploading InventoryBucket fixtures")
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    s3_client = session.client("s3")

    if not args.skip_source:
        upload_demo_source_objects(s3_client, args.source_bucket)
    if not args.skip_fixtures:
        upload_fixtures(s3_client, args.inventory_bucket)

    print("Upload completed successfully.")


if __name__ == "__main__":
    main()
