-- =============================================================================
-- Query: access_summary.sql
-- Purpose:
--   1. Aggregate access evidence (retrieval_requests, retrieved_bytes) by
--      prefix/filter from S3 Storage Class Analysis CSV.
--   2. Join with prefix-level Object Lock / Legal Hold protection counts from
--      S3 Inventory so the Rule Engine sees both access evidence and governance
--      locks without conflating LastModifiedDate with access frequency.
-- =============================================================================

WITH sca_by_prefix AS (
    SELECT
        filter_prefix AS prefix,
        configuration_id,
        storage_class,
        COALESCE(SUM(objects_count), 0) AS analyzed_object_count,
        COALESCE(SUM(storage_bytes), 0) AS analyzed_storage_bytes,
        COALESCE(SUM(retrieved_bytes), 0) AS total_retrieved_bytes,
        COALESCE(SUM(retrieval_requests), 0) AS total_retrieval_requests
    FROM s3_lifecycle_advisor.storage_class_analysis_csv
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
    FROM s3_lifecycle_advisor.object_inventory_parquet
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
ORDER BY prefix ASC;
