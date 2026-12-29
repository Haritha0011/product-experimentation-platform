# Databricks notebook source
# MAGIC %md
# MAGIC # Clickstream sessionization
# MAGIC Reads raw clickstream from S3, builds 30-minute sessions and engagement features, and writes
# MAGIC Delta tables plus a Parquet export that Snowflake loads with `COPY INTO`.
# MAGIC The logic lives in `spark/sessionize.py`, so the notebook, the Airflow task and the tests all
# MAGIC run the same code. Open this file from a Databricks Git folder.

# COMMAND ----------

dbutils.widgets.text("bucket", "s3://your-bucket", "Bucket")  # noqa: F821
dbutils.widgets.text("ds", "", "Landing date (blank = full rebuild)")  # noqa: F821
bucket = dbutils.widgets.get("bucket")  # noqa: F821
ds = dbutils.widgets.get("ds") or None  # noqa: F821

# COMMAND ----------

from sessionize import export_parquet, run  # noqa: E402

run(spark, f"{bucket}/raw", f"{bucket}/lake", ds)  # noqa: F821
export_parquet(spark, f"{bucket}/lake", f"{bucket}/curated")  # noqa: F821

# COMMAND ----------

# MAGIC %md ## Sanity checks

# COMMAND ----------

sessions = spark.read.format("delta").load(f"{bucket}/lake/sessions")  # noqa: F821
display(sessions.groupBy("device").count())  # noqa: F821
display(spark.read.format("delta").load(f"{bucket}/lake/user_features").limit(20))  # noqa: F821
