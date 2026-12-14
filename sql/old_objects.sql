-- =============================================================================
-- Query: old_objects.sql
-- Purpose: Identify STANDARD objects eligible by age & size criteria:
--          - is_latest = true
--          - is_delete_marker = false
--          - storage_class = 'STANDARD'
--          - size >= 131072 (128 KiB minimum transition threshold)
--          - last_modified_date < current_timestamp - interval '30' day
--
-- Note: LastModifiedDate is AGE evidence only (NOT last accessed time).
--       Combine with access_summary.sql before recommending STANDARD_IA.
-- =============================================================================

SELECT
    CASE
        WHEN strpos(key, '/') > 0 THEN substr(key, 1, strpos(key, '/'))
        ELSE ''
    END AS prefix,
    key,
    size,
    ROUND(size / 1048576.0, 4) AS size_mib,
    last_modified_date,
    date_diff('day', last_modified_date, current_timestamp) AS age_days,
    storage_class,
    COALESCE(object_lock_mode, '') AS object_lock_mode,
    COALESCE(object_lock_legal_hold_status, 'OFF') AS object_lock_legal_hold_status
FROM s3_lifecycle_advisor.object_inventory_parquet
WHERE is_latest = true
  AND is_delete_marker = false
  AND storage_class = 'STANDARD'
  AND size >= 131072
  AND last_modified_date < current_timestamp - interval '30' day
ORDER BY size DESC, last_modified_date ASC;
