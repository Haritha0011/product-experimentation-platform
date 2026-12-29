-- Run once as ACCOUNTADMIN. Replace the bucket name and AWS role ARN.
create warehouse if not exists transform_wh
    warehouse_size = 'XSMALL' auto_suspend = 60 auto_resume = true initially_suspended = true;
create database if not exists product_analytics;
create schema if not exists product_analytics.raw;

create role if not exists transformer;
grant usage, operate on warehouse transform_wh to role transformer;
grant all on database product_analytics to role transformer;
grant all on schema product_analytics.raw to role transformer;
grant all on future tables in schema product_analytics.raw to role transformer;

-- Read-only role for Power BI.
create role if not exists reporter;
grant usage on warehouse transform_wh to role reporter;
grant usage on database product_analytics to role reporter;
grant usage on future schemas in database product_analytics to role reporter;
grant select on future tables in database product_analytics to role reporter;

create storage integration if not exists s3_landing
    type = external_stage
    storage_provider = 's3'
    enabled = true
    storage_aws_role_arn = 'arn:aws:iam::<account-id>:role/snowflake-landing-reader'
    storage_allowed_locations = ('s3://<your-bucket>/');
grant usage on integration s3_landing to role transformer;
-- desc integration s3_landing;  -- gives the IAM user and external id for the AWS trust policy

create file format if not exists product_analytics.raw.parquet_utc
    type = parquet use_logical_type = true;
create stage if not exists product_analytics.raw.landing
    url = 's3://<your-bucket>/'
    storage_integration = s3_landing
    file_format = product_analytics.raw.parquet_utc;
grant usage on file format product_analytics.raw.parquet_utc to role transformer;
grant usage on stage product_analytics.raw.landing to role transformer;
