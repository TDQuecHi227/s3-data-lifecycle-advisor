"""Read-only AWS Glue Data Catalog adapter."""

from __future__ import annotations

from typing import Any

import boto3


class GlueAdapter:
    """Wrapper around AWS Glue Data Catalog read APIs."""

    def __init__(self, client: Any | None = None, region_name: str | None = None) -> None:
        self._client = client or boto3.client("glue", region_name=region_name)

    def get_database(self, database_name: str) -> dict[str, Any]:
        response = self._client.get_database(Name=database_name)
        return dict(response.get("Database", {}))

    def get_table(self, database_name: str, table_name: str) -> dict[str, Any]:
        response = self._client.get_table(DatabaseName=database_name, Name=table_name)
        return dict(response.get("Table", {}))

    def list_tables(self, database_name: str) -> list[dict[str, Any]]:
        tables: list[dict[str, Any]] = []
        paginator = self._client.get_paginator("get_tables")
        for page in paginator.paginate(DatabaseName=database_name):
            tables.extend(page.get("TableList", []))
        return tables
