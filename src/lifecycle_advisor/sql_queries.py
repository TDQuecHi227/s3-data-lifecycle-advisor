"""Parameterized Athena SQL queries matching sql/*.sql (zero SELECT * usage)."""

from __future__ import annotations

ALLOWED_INVENTORY_TABLES = {
    "parquet": "object_inventory_parquet",
    "csv": "object_inventory_csv",
}


def get_inventory_table_name(inventory_format: str) -> str:
    fmt = inventory_format.strip().lower()
    if fmt not in ALLOWED_INVENTORY_TABLES:
        raise ValueError(f"Unsupported inventory_format: {inventory_format!r}")
    return ALLOWED_INVENTORY_TABLES[fmt]


def build_storage_by_class_sql(database: str, inventory_table: str) -> str:
    return f"""
SELECT
    storage_class,
    COUNT(1) AS object_count,
    COALESCE(SUM(size), 0) AS total_bytes,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS total_gib
FROM {database}.{inventory_table}
WHERE is_latest = true
  AND is_delete_marker = false
GROUP BY storage_class
ORDER BY total_bytes DESC
""".strip()


def build_old_objects_sql(database: str, inventory_table: str) -> str:
    if inventory_table == "object_inventory_csv":
        ts_expr = "from_iso8601_timestamp(last_modified_date)"
    else:
        ts_expr = "last_modified_date"
    return f"""
SELECT
    CASE
        WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
        ELSE ''
    END AS prefix,
    key,
    size,
    ROUND(size / 1048576.0, 4) AS size_mib,
    {ts_expr} AS last_modified_date,
    date_diff('day', {ts_expr}, current_timestamp) AS age_days,
    storage_class,
    COALESCE(object_lock_mode, '') AS object_lock_mode,
    COALESCE(object_lock_legal_hold_status, 'OFF') AS object_lock_legal_hold_status
FROM {database}.{inventory_table}
WHERE is_latest = true
  AND is_delete_marker = false
  AND storage_class = 'STANDARD'
  AND size >= 131072
  AND {ts_expr} < current_timestamp - interval '30' day
ORDER BY size DESC, {ts_expr} ASC
""".strip()


def build_noncurrent_versions_sql(database: str, inventory_table: str) -> str:
    if inventory_table == "object_inventory_csv":
        ts_expr = "from_iso8601_timestamp(last_modified_date)"
    else:
        ts_expr = "last_modified_date"
    return f"""
SELECT
    CASE
        WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
        ELSE ''
    END AS prefix,
    key,
    COUNT(1) AS noncurrent_version_count,
    COALESCE(SUM(size), 0) AS noncurrent_total_bytes,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS noncurrent_total_gib,
    MIN({ts_expr}) AS oldest_noncurrent_date,
    MAX({ts_expr}) AS newest_noncurrent_date
FROM {database}.{inventory_table}
WHERE is_latest = false
  AND is_delete_marker = false
GROUP BY
    CASE
        WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
        ELSE ''
    END,
    key
HAVING COUNT(1) > 5
ORDER BY noncurrent_version_count DESC, noncurrent_total_bytes DESC
""".strip()


def build_access_summary_sql(
    database: str,
    inventory_table: str,
    sca_table: str = "storage_class_analysis_csv",
) -> str:
    return f"""
WITH sca_by_prefix AS (
    SELECT
        filter_prefix AS prefix,
        configuration_id,
        storage_class,
        COALESCE(SUM(objects_count), 0) AS analyzed_object_count,
        COALESCE(SUM(storage_bytes), 0) AS analyzed_storage_bytes,
        COALESCE(SUM(retrieved_bytes), 0) AS total_retrieved_bytes,
        COALESCE(SUM(retrieval_requests), 0) AS total_retrieval_requests
    FROM {database}.{sca_table}
    GROUP BY filter_prefix, configuration_id, storage_class
),
lock_by_prefix AS (
    SELECT
        CASE
            WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
            ELSE ''
        END AS prefix,
        COUNT(1) AS latest_object_count,
        SUM(CASE WHEN size < 131072 THEN 1 ELSE 0 END) AS small_object_count,
        SUM(
            CASE
                WHEN object_lock_mode IS NOT NULL AND object_lock_mode <> '' THEN 1
                ELSE 0
            END
        ) AS object_lock_count,
        SUM(
            CASE
                WHEN UPPER(COALESCE(object_lock_legal_hold_status, 'OFF')) = 'ON' THEN 1
                ELSE 0
            END
        ) AS legal_hold_count
    FROM {database}.{inventory_table}
    WHERE is_latest = true
      AND is_delete_marker = false
    GROUP BY
        CASE
            WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
            ELSE ''
        END
)
SELECT
    COALESCE(l.prefix, s.prefix) AS prefix,
    COALESCE(s.configuration_id, 'none') AS configuration_id,
    COALESCE(s.storage_class, 'STANDARD') AS storage_class,
    COALESCE(l.latest_object_count, 0) AS latest_object_count,
    COALESCE(l.small_object_count, 0) AS small_object_count,
    COALESCE(l.object_lock_count, 0) AS object_lock_count,
    COALESCE(l.legal_hold_count, 0) AS legal_hold_count,
    s.total_retrieval_requests,
    s.total_retrieved_bytes,
    CASE
        WHEN s.total_retrieval_requests IS NULL THEN false
        ELSE true
    END AS has_access_evidence
FROM lock_by_prefix l
FULL OUTER JOIN sca_by_prefix s
    ON l.prefix = s.prefix
ORDER BY prefix ASC
""".strip()
