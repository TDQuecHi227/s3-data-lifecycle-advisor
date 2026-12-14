-- =============================================================================
-- Query: storage_by_class.sql
-- Purpose: Summarize current (latest, non-delete-marker) object counts and
--          storage size in bytes and GiB grouped by S3 storage_class.
-- =============================================================================

SELECT
    storage_class,
    COUNT(1) AS object_count,
    COALESCE(SUM(size), 0) AS total_bytes,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS total_gib
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = true
  AND is_delete_marker = false
GROUP BY storage_class
ORDER BY total_bytes DESC;
