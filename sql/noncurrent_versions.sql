-- =============================================================================
-- Query: noncurrent_versions.sql
-- Purpose: Find object keys accumulating more than 5 noncurrent versions
--          (excluding delete markers) to flag missing NoncurrentVersion rules.
-- =============================================================================

SELECT
    CASE
        WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
        ELSE ''
    END AS prefix,
    key,
    COUNT(1) AS noncurrent_version_count,
    COALESCE(SUM(size), 0) AS noncurrent_total_bytes,
    ROUND(COALESCE(SUM(size), 0) / 1073741824.0, 6) AS noncurrent_total_gib,
    MIN(last_modified_date) AS oldest_noncurrent_date,
    MAX(last_modified_date) AS newest_noncurrent_date
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = false
  AND is_delete_marker = false
GROUP BY
    CASE
        WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
        ELSE ''
    END,
    key
HAVING COUNT(1) > 5
ORDER BY noncurrent_version_count DESC, noncurrent_total_bytes DESC;
