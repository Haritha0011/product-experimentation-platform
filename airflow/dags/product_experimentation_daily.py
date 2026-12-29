"""Daily batch: raw clickstream -> Spark sessions -> warehouse -> dbt layers -> stats readout.

PIPELINE_TARGET=local  runs Spark and DuckDB inside the container (default).
PIPELINE_TARGET=cloud  uploads to S3, sessionizes on Databricks and builds in Snowflake.
"""

import os
from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

PROJECT = os.getenv("PROJECT_DIR", "/opt/project")
BIN = os.getenv("PIPELINE_BIN", "/opt/pipeline/bin")  # venv kept apart from Airflow's own packages
CLOUD = os.getenv("PIPELINE_TARGET", "local") == "cloud"
DBT = f"cd {PROJECT}/dbt && {BIN}/dbt"


def bash(task_id, command, **kwargs):
    return BashOperator(task_id=task_id, bash_command=command, append_env=True, **kwargs)


def sessionize_task():
    if not CLOUD:
        return bash(
            "sessionize_clickstream",
            f"cd {PROJECT} && {BIN}/python spark/sessionize.py --ds {{{{ ds }}}}",
        )
    from airflow.providers.databricks.operators.databricks import DatabricksSubmitRunOperator

    return DatabricksSubmitRunOperator(
        task_id="sessionize_clickstream",
        databricks_conn_id="databricks_default",
        json={
            "run_name": "sessionize {{ ds }}",
            "tasks": [
                {
                    "task_key": "sessionize",
                    "notebook_task": {
                        "notebook_path": os.environ["DATABRICKS_NOTEBOOK_PATH"],
                        "base_parameters": {
                            "bucket": f"s3://{os.environ['S3_BUCKET']}",
                            "ds": "{{ ds }}",
                        },
                    },
                }
            ],
        },
    )


with DAG(
    dag_id="product_experimentation_daily",
    description=__doc__,
    schedule="@daily",
    start_date=datetime(2026, 1, 5),
    end_date=datetime(2026, 8, 4),
    catchup=False,
    max_active_runs=1,
    default_args={
        "owner": "analytics",
        "retries": 2,
        "retry_delay": timedelta(minutes=5),
        "execution_timeout": timedelta(hours=1),
    },
    tags=["elt", "dbt", "experimentation"],
) as dag:
    check_landing = bash(
        "check_raw_partition",
        f"test -s {PROJECT}/data/raw/clickstream/dt={{{{ ds }}}}/part-000.parquet",
    )
    sessionize = sessionize_task()
    if CLOUD:
        upload = bash(
            "upload_to_s3",
            f"cd {PROJECT} && {BIN}/python ingestion/upload_to_s3.py --ds {{{{ ds }}}}",
        )
        check_landing >> upload >> sessionize
    else:
        check_landing >> sessionize

    loader = "load_snowflake.py" if CLOUD else "load_duckdb.py"
    load = bash("load_warehouse", f"cd {PROJECT} && {BIN}/python warehouse/{loader}")
    freshness = bash("dbt_source_freshness", f"{DBT} source freshness")
    staging = bash("dbt_build_staging", f"{DBT} build --select path:seeds path:models/staging")
    # Tests that span layers wait until every model they read has been built.
    intermediate = bash(
        "dbt_build_intermediate",
        f"{DBT} build --select dim_date path:models/intermediate --indirect-selection cautious",
    )
    marts = bash("dbt_build_marts", f"{DBT} build --select path:models/marts path:tests")

    sessionize >> load >> freshness >> staging >> intermediate >> marts

    if (
        not CLOUD
    ):  # the readout reads the DuckDB file; point it at Snowflake to use it in cloud mode
        readout = bash(
            "experiment_readout",
            # The trailing space stops Airflow from treating "….sh" as a template file to load.
            f"cd {PROJECT} && PATH={BIN}:$PATH bash analytics/run_readout.sh ",
        )
        marts >> readout
