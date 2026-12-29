FROM eclipse-temurin:21-jre AS java

FROM apache/airflow:3.4.1-python3.12

COPY --from=java /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH

USER root
RUN install -d -o airflow -g 0 /opt/pipeline /opt/project
USER airflow

RUN pip install --no-cache-dir "apache-airflow==3.4.1" apache-airflow-providers-databricks

# Spark, dbt and the stats libraries live in their own venv so they cannot clash with Airflow.
COPY requirements.txt requirements-snowflake.txt /tmp/
RUN python -m venv /opt/pipeline \
    && /opt/pipeline/bin/pip install --no-cache-dir -r /tmp/requirements.txt -r /tmp/requirements-snowflake.txt
