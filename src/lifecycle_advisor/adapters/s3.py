"""Read-only Amazon S3 adapter for lifecycle config, versioning, lock, and inventory freshness."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError


class S3Adapter:
    """Strictly read-only S3 client wrapper (zero destructive or mutation operations)."""

    def __init__(self, client: Any | None = None, region_name: str | None = None) -> None:
        self._client = client or boto3.client("s3", region_name=region_name)

    def get_bucket_lifecycle_rules(self, bucket_name: str) -> tuple[list[dict[str, Any]], bool]:
        """Return (rules, has_configuration). Safely returns ([], False) when no lifecycle exists."""
        try:
            response = self._client.get_bucket_lifecycle_configuration(Bucket=bucket_name)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code == "NoSuchLifecycleConfiguration":
                return [], False
            raise
        rules = list(response.get("Rules", []))
        return rules, True

    def get_bucket_versioning_status(self, bucket_name: str) -> str:
        """Return 'Enabled', 'Suspended', or 'Disabled'."""
        response = self._client.get_bucket_versioning(Bucket=bucket_name)
        status = response.get("Status")
        return str(status) if status else "Disabled"

    def get_object_lock_configuration(self, bucket_name: str) -> dict[str, Any]:
        """Return bucket Object Lock configuration, or a safe fallback if not configured/accessible."""
        try:
            response = self._client.get_object_lock_configuration(Bucket=bucket_name)
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "")
            if error_code in {
                "ObjectLockConfigurationNotFoundError",
                "NoSuchObjectLockConfiguration",
            }:
                return {"ObjectLockEnabled": "Disabled"}
            if error_code == "AccessDenied":
                return {
                    "ObjectLockEnabled": "Unknown",
                    "Reason": "AccessDenied: missing s3:GetBucketObjectLockConfiguration permission",
                }
            raise
        return dict(response.get("ObjectLockConfiguration", {"ObjectLockEnabled": "Disabled"}))

    def get_latest_inventory_timestamp(
        self,
        inventory_bucket: str,
        prefix: str = "",
    ) -> tuple[datetime | None, str | None]:
        """Find the freshest inventory timestamp under inventory_bucket/prefix.

        If a manifest.json object exists with a 'creationTimestamp' (epoch ms), its timestamp
        is preferred; otherwise the newest object's LastModified UTC timestamp is returned.
        """
        paginator = self._client.get_paginator("list_objects_v2")
        latest_obj: dict[str, Any] | None = None
        latest_manifest: dict[str, Any] | None = None

        for page in paginator.paginate(Bucket=inventory_bucket, Prefix=prefix):
            for obj in page.get("Contents", []):
                key = obj.get("Key", "")
                if key.endswith("/"):
                    continue
                last_modified = obj.get("LastModified")
                if last_modified is None:
                    continue
                if key.endswith("manifest.json"):
                    if latest_manifest is None or last_modified > latest_manifest["LastModified"]:
                        latest_manifest = obj
                if latest_obj is None or last_modified > latest_obj["LastModified"]:
                    latest_obj = obj

        if latest_manifest is not None:
            manifest_key = latest_manifest["Key"]
            manifest_data = self.read_json_object(inventory_bucket, manifest_key)
            creation_ts = manifest_data.get("creationTimestamp")
            if creation_ts is not None:
                dt = datetime.fromtimestamp(int(creation_ts) / 1000.0, tz=timezone.utc)
                return dt, f"s3://{inventory_bucket}/{manifest_key}"
            ts = latest_manifest["LastModified"].astimezone(timezone.utc)
            return ts, f"s3://{inventory_bucket}/{manifest_key}"

        if latest_obj is None:
            return None, None

        ts = latest_obj["LastModified"].astimezone(timezone.utc)
        return ts, f"s3://{inventory_bucket}/{latest_obj['Key']}"

    def read_json_object(self, bucket_name: str, key: str) -> dict[str, Any]:
        """Read and parse a JSON object from S3 (e.g., manifest.json or lifecycle fixture)."""
        response = self._client.get_object(Bucket=bucket_name, Key=key)
        raw_bytes = response["Body"].read()
        return dict(json.loads(raw_bytes.decode("utf-8")))
