# Running on S3, Databricks and Snowflake

These steps create billable resources. The whole dataset is about 0.5 GB, and an XS Snowflake warehouse
is enough. Set a budget alert first.

1. **S3.** Create a private bucket. Copy `.env.example` to `.env` and fill it in. Then run
   `python ingestion/upload_to_s3.py --bucket <bucket>`.
2. **Databricks.** Give the workspace read and write access to the bucket. Add this repository as a Git folder,
   open `spark/databricks_sessionize.py`, set the bucket and run it. It writes `lake/` (Delta) and `curated/` (Parquet).
3. **Snowflake.** Edit the bucket and role ARN in `warehouse/snowflake/01_setup.sql` and run it. Create a user
   with key-pair login and the `transformer` role. Then:

   ```bash
   pip install -r requirements-snowflake.txt
   python warehouse/load_snowflake.py
   cd dbt && DBT_TARGET=prod dbt build --profiles-dir .
   ```
4. **Airflow.** Set `PIPELINE_TARGET=cloud` in `.env` and start the compose file. The DAG then uploads,
   triggers Databricks, loads Snowflake and runs dbt there.
5. **Power BI.** Connect with the `reporter` role and follow `bi/POWER_BI.md`.
