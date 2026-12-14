#!/usr/bin/env python3
"""Apply the daily Parquet S3 Inventory configuration after CDK deployment.

The destination bucket policy is created by StorageStack. Apply this
configuration after both stacks are deployed so S3 can validate that policy.
"""

import argparse

import boto3


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-bucket", required=True)
    parser.add_argument("--inventory-bucket", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--profile", help="Optional AWS CLI profile name")
    parser.add_argument("--source-prefix", default="")
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    s3_client = session.client("s3")
    identity = session.client("sts").get_caller_identity()
    partition = identity["Arn"].split(":", 2)[1]

    inventory_configuration = {
        "Destination": {
            "S3BucketDestination": {
                "AccountId": identity["Account"],
                "Bucket": f"arn:{partition}:s3:::{args.inventory_bucket}",
                "Format": "Parquet",
                "Prefix": "inventory/source",
                "Encryption": {"SSES3": {}},
            }
        },
        "IsEnabled": True,
        "Id": "daily-source-inventory-parquet",
        "IncludedObjectVersions": "All",
        "Schedule": {"Frequency": "Daily"},
        "OptionalFields": [
            "Size",
            "LastModifiedDate",
            "StorageClass",
            "ObjectLockRetainUntilDate",
            "ObjectLockMode",
            "ObjectLockLegalHoldStatus",
        ],
    }
    if args.source_prefix:
        inventory_configuration["Filter"] = {"Prefix": args.source_prefix}

    s3_client.put_bucket_inventory_configuration(
        Bucket=args.source_bucket,
        Id=inventory_configuration["Id"],
        InventoryConfiguration=inventory_configuration,
    )
    print(
        "Configured daily Parquet inventory: "
        f"s3://{args.source_bucket} -> s3://{args.inventory_bucket}/inventory/source"
    )


if __name__ == "__main__":
    main()
