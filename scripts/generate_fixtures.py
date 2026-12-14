#!/usr/bin/env python3
"""Generate fixtures/inventory.parquet from fixtures/inventory.csv with Athena-compatible types."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

REPO_ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = REPO_ROOT / "fixtures" / "inventory.csv"
PARQUET_PATH = REPO_ROOT / "fixtures" / "inventory.parquet"

INVENTORY_SCHEMA = pa.schema(
    [
        pa.field("bucket", pa.string(), nullable=False),
        pa.field("key", pa.string(), nullable=False),
        pa.field("version_id", pa.string(), nullable=True),
        pa.field("is_latest", pa.bool_(), nullable=False),
        pa.field("is_delete_marker", pa.bool_(), nullable=False),
        pa.field("size", pa.int64(), nullable=False),
        pa.field("last_modified_date", pa.timestamp("ms"), nullable=False),
        pa.field("storage_class", pa.string(), nullable=False),
        pa.field("object_lock_retain_until_date", pa.timestamp("ms"), nullable=True),
        pa.field("object_lock_mode", pa.string(), nullable=True),
        pa.field("object_lock_legal_hold_status", pa.string(), nullable=True),
    ]
)


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() == "true"


def _parse_timestamp(raw: str) -> datetime | None:
    value = raw.strip()
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _parse_nullable_str(raw: str) -> str | None:
    value = raw.strip()
    return value if value else None


def generate_inventory_parquet(
    csv_path: Path = CSV_PATH,
    parquet_path: Path = PARQUET_PATH,
) -> int:
    columns: dict[str, list[object]] = {field.name: [] for field in INVENTORY_SCHEMA}

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            columns["bucket"].append(row["bucket"].strip())
            columns["key"].append(row["key"].strip())
            columns["version_id"].append(_parse_nullable_str(row["version_id"]))
            columns["is_latest"].append(_parse_bool(row["is_latest"]))
            columns["is_delete_marker"].append(_parse_bool(row["is_delete_marker"]))
            columns["size"].append(int(row["size"]))
            columns["last_modified_date"].append(_parse_timestamp(row["last_modified_date"]))
            columns["storage_class"].append(row["storage_class"].strip())
            columns["object_lock_retain_until_date"].append(
                _parse_timestamp(row["object_lock_retain_until_date"])
            )
            columns["object_lock_mode"].append(_parse_nullable_str(row["object_lock_mode"]))
            columns["object_lock_legal_hold_status"].append(
                _parse_nullable_str(row["object_lock_legal_hold_status"])
            )

    table = pa.table(columns, schema=INVENTORY_SCHEMA)
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, parquet_path, compression="snappy")
    return table.num_rows


def main() -> None:
    row_count = generate_inventory_parquet()
    print(f"Generated {PARQUET_PATH} with {row_count} rows.")


if __name__ == "__main__":
    main()
