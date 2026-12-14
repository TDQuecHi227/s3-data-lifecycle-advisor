from pathlib import Path

import aws_cdk as cdk
from aws_cdk import (
    Aws,
    CfnOutput,
    CfnParameter,
    Duration,
    aws_athena as athena,
    aws_glue as glue,
    aws_iam as iam,
    aws_lambda as lambda_,
)
from constructs import Construct

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"

DEFAULT_SOURCE_BUCKET = "storagestack-sourcebucketddd2130a-jwlvtkenmno2"
DEFAULT_INVENTORY_BUCKET = "storagestack-inventorybucketa869b8cb-avjp9csg1wtb"
DEFAULT_QUERY_RESULTS_BUCKET = "storagestack-queryresultsbucketa33a3e24-erkccdblo22b"
DEFAULT_INVENTORY_ANALYTICS_ROLE_ARN = (
    "arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorInventoryAnalyticsReader"
)
DEFAULT_LIFECYCLE_READER_ROLE_ARN = (
    "arn:aws:iam::800380166436:role/S3DataLifecycleAdvisorLifecycleReader"
)


class AnalyticsStack(cdk.Stack):
    """TV2 Data & Analytics Stack: Glue Data Catalog, Athena Workgroup, and 4 input Lambdas."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        source_bucket_param = CfnParameter(
            self,
            "SourceBucketName",
            type="String",
            default=DEFAULT_SOURCE_BUCKET,
            description="Existing SourceBucket name from StorageStack.",
        )
        inventory_bucket_param = CfnParameter(
            self,
            "InventoryBucketName",
            type="String",
            default=DEFAULT_INVENTORY_BUCKET,
            description="Existing InventoryBucket name from StorageStack.",
        )
        query_results_bucket_param = CfnParameter(
            self,
            "QueryResultsBucketName",
            type="String",
            default=DEFAULT_QUERY_RESULTS_BUCKET,
            description="Existing QueryResultsBucket name from StorageStack.",
        )
        inventory_analytics_role_param = CfnParameter(
            self,
            "InventoryAnalyticsReaderRoleArn",
            type="String",
            default=DEFAULT_INVENTORY_ANALYTICS_ROLE_ARN,
            description="Existing IAM Role ARN for Inventory/Athena/Glue Lambdas from IamStack.",
        )
        lifecycle_reader_role_param = CfnParameter(
            self,
            "LifecycleReaderRoleArn",
            type="String",
            default=DEFAULT_LIFECYCLE_READER_ROLE_ARN,
            description="Existing IAM Role ARN for SourceBucket read-only Lambdas from IamStack.",
        )

        database_name = "s3_lifecycle_advisor"
        workgroup_name = "s3-lifecycle-advisor-workgroup"

        # 1. AWS Glue Database
        self.glue_database = glue.CfnDatabase(
            self,
            "LifecycleAdvisorGlueDatabase",
            catalog_id=Aws.ACCOUNT_ID,
            database_input=glue.CfnDatabase.DatabaseInputProperty(
                name=database_name,
                description=(
                    "Glue Data Catalog for S3 Data Lifecycle Advisor "
                    "(S3 Inventory metadata + Storage Class Analysis access evidence)."
                ),
            ),
        )

        inventory_columns_csv = [
            glue.CfnTable.ColumnProperty(name="bucket", type="string"),
            glue.CfnTable.ColumnProperty(name="key", type="string"),
            glue.CfnTable.ColumnProperty(name="version_id", type="string"),
            glue.CfnTable.ColumnProperty(name="is_latest", type="boolean"),
            glue.CfnTable.ColumnProperty(name="is_delete_marker", type="boolean"),
            glue.CfnTable.ColumnProperty(name="size", type="bigint"),
            glue.CfnTable.ColumnProperty(name="last_modified_date", type="string"),
            glue.CfnTable.ColumnProperty(name="storage_class", type="string"),
            glue.CfnTable.ColumnProperty(name="object_lock_retain_until_date", type="string"),
            glue.CfnTable.ColumnProperty(name="object_lock_mode", type="string"),
            glue.CfnTable.ColumnProperty(name="object_lock_legal_hold_status", type="string"),
        ]

        inventory_columns_parquet = [
            glue.CfnTable.ColumnProperty(name="bucket", type="string"),
            glue.CfnTable.ColumnProperty(name="key", type="string"),
            glue.CfnTable.ColumnProperty(name="version_id", type="string"),
            glue.CfnTable.ColumnProperty(name="is_latest", type="boolean"),
            glue.CfnTable.ColumnProperty(name="is_delete_marker", type="boolean"),
            glue.CfnTable.ColumnProperty(name="size", type="bigint"),
            glue.CfnTable.ColumnProperty(name="last_modified_date", type="timestamp"),
            glue.CfnTable.ColumnProperty(name="storage_class", type="string"),
            glue.CfnTable.ColumnProperty(name="object_lock_retain_until_date", type="timestamp"),
            glue.CfnTable.ColumnProperty(name="object_lock_mode", type="string"),
            glue.CfnTable.ColumnProperty(name="object_lock_legal_hold_status", type="string"),
        ]

        sca_columns = [
            glue.CfnTable.ColumnProperty(name="report_date", type="string"),
            glue.CfnTable.ColumnProperty(name="bucket_name", type="string"),
            glue.CfnTable.ColumnProperty(name="configuration_id", type="string"),
            glue.CfnTable.ColumnProperty(name="filter_prefix", type="string"),
            glue.CfnTable.ColumnProperty(name="storage_class", type="string"),
            glue.CfnTable.ColumnProperty(name="object_age_bucket", type="string"),
            glue.CfnTable.ColumnProperty(name="storage_bytes", type="bigint"),
            glue.CfnTable.ColumnProperty(name="objects_count", type="bigint"),
            glue.CfnTable.ColumnProperty(name="retrieved_bytes", type="bigint"),
            glue.CfnTable.ColumnProperty(name="retrieval_requests", type="bigint"),
            glue.CfnTable.ColumnProperty(name="upload_bytes", type="bigint"),
        ]

        # 2. Glue External Table: object_inventory_csv
        self.inventory_csv_table = glue.CfnTable(
            self,
            "ObjectInventoryCsvTable",
            catalog_id=Aws.ACCOUNT_ID,
            database_name=database_name,
            table_input=glue.CfnTable.TableInputProperty(
                name="object_inventory_csv",
                table_type="EXTERNAL_TABLE",
                parameters={
                    "classification": "csv",
                    "skip.header.line.count": "1",
                    "EXTERNAL": "TRUE",
                },
                storage_descriptor=glue.CfnTable.StorageDescriptorProperty(
                    columns=inventory_columns_csv,
                    location=f"s3://{inventory_bucket_param.value_as_string}/fixtures/inventory-csv/",
                    input_format="org.apache.hadoop.mapred.TextInputFormat",
                    output_format="org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat",
                    serde_info=glue.CfnTable.SerdeInfoProperty(
                        serialization_library="org.apache.hadoop.hive.serde2.OpenCSVSerde",
                        parameters={
                            "separatorChar": ",",
                            "quoteChar": '"',
                            "escapeChar": "\\",
                        },
                    ),
                ),
            ),
        )
        self.inventory_csv_table.add_dependency(self.glue_database)

        # 3. Glue External Table: object_inventory_parquet
        self.inventory_parquet_table = glue.CfnTable(
            self,
            "ObjectInventoryParquetTable",
            catalog_id=Aws.ACCOUNT_ID,
            database_name=database_name,
            table_input=glue.CfnTable.TableInputProperty(
                name="object_inventory_parquet",
                table_type="EXTERNAL_TABLE",
                parameters={
                    "classification": "parquet",
                    "parquet.compression": "SNAPPY",
                    "EXTERNAL": "TRUE",
                },
                storage_descriptor=glue.CfnTable.StorageDescriptorProperty(
                    columns=inventory_columns_parquet,
                    location=f"s3://{inventory_bucket_param.value_as_string}/fixtures/inventory-parquet/",
                    input_format="org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
                    output_format="org.apache.hadoop.hive.ql.io.parquet.MapredParquetOutputFormat",
                    serde_info=glue.CfnTable.SerdeInfoProperty(
                        serialization_library="org.apache.hadoop.hive.ql.io.parquet.serde.ParquetHiveSerDe",
                        parameters={"serialization.format": "1"},
                    ),
                ),
            ),
        )
        self.inventory_parquet_table.add_dependency(self.glue_database)

        # 4. Glue External Table: storage_class_analysis_csv
        self.sca_csv_table = glue.CfnTable(
            self,
            "StorageClassAnalysisCsvTable",
            catalog_id=Aws.ACCOUNT_ID,
            database_name=database_name,
            table_input=glue.CfnTable.TableInputProperty(
                name="storage_class_analysis_csv",
                table_type="EXTERNAL_TABLE",
                parameters={
                    "classification": "csv",
                    "skip.header.line.count": "1",
                    "EXTERNAL": "TRUE",
                },
                storage_descriptor=glue.CfnTable.StorageDescriptorProperty(
                    columns=sca_columns,
                    location=f"s3://{inventory_bucket_param.value_as_string}/fixtures/storage-class-analysis/",
                    input_format="org.apache.hadoop.mapred.TextInputFormat",
                    output_format="org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat",
                    serde_info=glue.CfnTable.SerdeInfoProperty(
                        serialization_library="org.apache.hadoop.hive.serde2.lazy.LazySimpleSerDe",
                        parameters={
                            "field.delim": ",",
                            "serialization.format": ",",
                        },
                    ),
                ),
            ),
        )
        self.sca_csv_table.add_dependency(self.glue_database)

        # 5. Amazon Athena Workgroup with encrypted output in QueryResultsBucket
        self.athena_workgroup = athena.CfnWorkGroup(
            self,
            "LifecycleAdvisorAthenaWorkgroup",
            name=workgroup_name,
            description="Athena Workgroup for S3 Data Lifecycle Advisor analytics queries.",
            state="ENABLED",
            recursive_delete_option=True,
            work_group_configuration=athena.CfnWorkGroup.WorkGroupConfigurationProperty(
                enforce_work_group_configuration=True,
                publish_cloud_watch_metrics_enabled=True,
                result_configuration=athena.CfnWorkGroup.ResultConfigurationProperty(
                    output_location=f"s3://{query_results_bucket_param.value_as_string}/athena-results/",
                    encryption_configuration=athena.CfnWorkGroup.EncryptionConfigurationProperty(
                        encryption_option="SSE_S3",
                    ),
                ),
            ),
        )

        # 6. Import existing least-privilege IAM Roles from IamStack (immutable)
        inventory_analytics_role = iam.Role.from_role_arn(
            self,
            "ImportedInventoryAnalyticsReaderRole",
            role_arn=inventory_analytics_role_param.value_as_string,
            mutable=False,
        )
        lifecycle_reader_role = iam.Role.from_role_arn(
            self,
            "ImportedLifecycleReaderRole",
            role_arn=lifecycle_reader_role_param.value_as_string,
            mutable=False,
        )

        lambda_code = lambda_.Code.from_asset(str(SRC_DIR))
        common_env = {
            "ALLOWED_BUCKETS": source_bucket_param.value_as_string,
            "SOURCE_BUCKET_NAME": source_bucket_param.value_as_string,
            "INVENTORY_BUCKET_NAME": inventory_bucket_param.value_as_string,
            "QUERY_RESULTS_BUCKET_NAME": query_results_bucket_param.value_as_string,
            "GLUE_DATABASE_NAME": database_name,
            "ATHENA_WORKGROUP_NAME": workgroup_name,
            "FRESHNESS_THRESHOLD_HOURS": "48",
            "ATHENA_QUERY_TIMEOUT_SECONDS": "60",
        }

        self.validate_input_fn = lambda_.Function(
            self,
            "ValidateInputFunction",
            function_name="s3-lifecycle-advisor-validate-input",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.validate_input.handler",
            code=lambda_code,
            role=lifecycle_reader_role,
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
        )

        self.check_freshness_fn = lambda_.Function(
            self,
            "CheckFreshnessFunction",
            function_name="s3-lifecycle-advisor-check-freshness",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.check_freshness.handler",
            code=lambda_code,
            role=inventory_analytics_role,
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
        )

        self.read_lifecycle_config_fn = lambda_.Function(
            self,
            "ReadLifecycleConfigFunction",
            function_name="s3-lifecycle-advisor-read-lifecycle-config",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.read_lifecycle_config.handler",
            code=lambda_code,
            role=lifecycle_reader_role,
            timeout=Duration.seconds(30),
            memory_size=256,
            environment=common_env,
        )

        self.run_athena_queries_fn = lambda_.Function(
            self,
            "RunAthenaQueriesFunction",
            function_name="s3-lifecycle-advisor-run-athena-queries",
            runtime=lambda_.Runtime.PYTHON_3_12,
            handler="lifecycle_advisor.handlers.run_athena_queries.handler",
            code=lambda_code,
            role=inventory_analytics_role,
            timeout=Duration.seconds(120),
            memory_size=512,
            environment=common_env,
        )

        # Outputs
        CfnOutput(self, "GlueDatabaseName", value=database_name)
        CfnOutput(self, "InventoryCsvTableName", value="object_inventory_csv")
        CfnOutput(self, "InventoryParquetTableName", value="object_inventory_parquet")
        CfnOutput(self, "StorageClassAnalysisTableName", value="storage_class_analysis_csv")
        CfnOutput(self, "AthenaWorkgroupName", value=workgroup_name)
        CfnOutput(self, "ValidateInputLambdaArn", value=self.validate_input_fn.function_arn)
        CfnOutput(self, "CheckFreshnessLambdaArn", value=self.check_freshness_fn.function_arn)
        CfnOutput(self, "ReadLifecycleConfigLambdaArn", value=self.read_lifecycle_config_fn.function_arn)
        CfnOutput(self, "RunAthenaQueriesLambdaArn", value=self.run_athena_queries_fn.function_arn)
