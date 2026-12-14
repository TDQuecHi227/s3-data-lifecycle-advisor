-- =============================================================================
-- DDL: Create Glue Database and External Tables for S3 Lifecycle Advisor
-- Target InventoryBucket (us-east-1):
--   storagestack-inventorybucketa869b8cb-avjp9csg1wtb
--
-- Note: S3 Inventory provides object metadata (size, last_modified_date,
-- storage_class, versions, Object Lock). It does NOT provide access frequency.
-- Access evidence comes separately from S3 Storage Class Analysis (CSV).
-- =============================================================================

CREATE DATABASE IF NOT EXISTS s3_lifecycle_advisor
COMMENT 'Glue Data Catalog for S3 Data Lifecycle Advisor (Inventory + Storage Class Analysis)';

-- 1) External table for CSV inventory fixture
CREATE EXTERNAL TABLE IF NOT EXISTS s3_lifecycle_advisor.object_inventory_csv (
    bucket STRING,
    key STRING,
    version_id STRING,
    is_latest BOOLEAN,
    is_delete_marker BOOLEAN,
    size BIGINT,
    last_modified_date STRING,
    storage_class STRING,
    object_lock_retain_until_date STRING,
    object_lock_mode STRING,
    object_lock_legal_hold_status STRING
)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.OpenCSVSerde'
WITH SERDEPROPERTIES (
    'separatorChar' = ',',
    'quoteChar' = '"',
    'escapeChar' = '\\'
)
STORED AS TEXTFILE
LOCATION 's3://storagestack-inventorybucketa869b8cb-avjp9csg1wtb/fixtures/inventory-csv/'
TBLPROPERTIES (
    'skip.header.line.count' = '1',
    'classification' = 'csv'
);

-- 2) External table for Parquet inventory (fixture and daily S3 Inventory Parquet)
CREATE EXTERNAL TABLE IF NOT EXISTS s3_lifecycle_advisor.object_inventory_parquet (
    bucket STRING,
    key STRING,
    version_id STRING,
    is_latest BOOLEAN,
    is_delete_marker BOOLEAN,
    size BIGINT,
    last_modified_date TIMESTAMP,
    storage_class STRING,
    object_lock_retain_until_date TIMESTAMP,
    object_lock_mode STRING,
    object_lock_legal_hold_status STRING
)
STORED AS PARQUET
LOCATION 's3://storagestack-inventorybucketa869b8cb-avjp9csg1wtb/fixtures/inventory-parquet/'
TBLPROPERTIES (
    'parquet.compression' = 'SNAPPY',
    'classification' = 'parquet'
);

-- 3) External table for S3 Storage Class Analysis (Access Evidence)
CREATE EXTERNAL TABLE IF NOT EXISTS s3_lifecycle_advisor.storage_class_analysis_csv (
    report_date STRING,
    bucket_name STRING,
    configuration_id STRING,
    filter_prefix STRING,
    storage_class STRING,
    object_age_bucket STRING,
    storage_bytes BIGINT,
    objects_count BIGINT,
    retrieved_bytes BIGINT,
    retrieval_requests BIGINT,
    upload_bytes BIGINT
)
ROW FORMAT SERDE 'org.apache.hadoop.hive.serde2.lazy.LazySimpleSerDe'
WITH SERDEPROPERTIES (
    'field.delim' = ',',
    'serialization.format' = ','
)
STORED AS TEXTFILE
LOCATION 's3://storagestack-inventorybucketa869b8cb-avjp9csg1wtb/fixtures/storage-class-analysis/'
TBLPROPERTIES (
    'skip.header.line.count' = '1',
    'classification' = 'csv'
);
