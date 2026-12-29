"""Sessionize raw clickstream with a 30-minute inactivity window and write Delta tables.

Works on a laptop (local Spark) and on Databricks (pass s3:// paths). Two modes:

  full:         python spark/sessionize.py --raw data/raw --out data/lake
  incremental:  python spark/sessionize.py --raw data/raw --out data/lake --ds 2026-08-02

Incremental runs rewrite only the session dates that newly landed files can touch. Events land up
to LATE_DAYS late, so a run for landing date D rebuilds session dates D-2..D and reads one extra
day of context, so a session that crosses midnight keeps its original start.
"""

import argparse
import datetime as dt

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

GAP_SECONDS = 30 * 60
LATE_DAYS = 2
BOT_EVENTS_PER_DAY = 500


def get_spark(app="sessionize") -> SparkSession:
    """Reuse the Databricks session if there is one, otherwise start local Spark with Delta."""
    active = SparkSession.getActiveSession()
    if active:
        return active
    from delta import configure_spark_with_delta_pip

    builder = (
        SparkSession.builder.appName(app)
        .master("local[*]")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog"
        )
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "16")
        .config("spark.driver.memory", "6g")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
    )
    return configure_spark_with_delta_pip(builder).getOrCreate()


def clean_events(raw: DataFrame) -> DataFrame:
    """Cast types, drop duplicate deliveries, and drop users with bot-like daily volume."""
    events = (
        raw.dropDuplicates(["event_id"])
        .withColumn("event_ts", F.to_timestamp("event_ts"))
        .withColumn("latency_ms", F.col("latency_ms").cast("int"))
        .withColumn("event_date", F.to_date("event_ts"))
        .drop("dt")
    )
    per_day = Window.partitionBy("user_id", "event_date")
    return (
        events.withColumn("_n", F.count("*").over(per_day))
        .where(F.col("_n") <= BOT_EVENTS_PER_DAY)
        .drop("_n")
    )


def sessionize(events: DataFrame) -> DataFrame:
    """Start a new session after more than 30 minutes without an event."""
    w = Window.partitionBy("user_id").orderBy("event_ts", "event_id")
    gap = F.col("event_ts").cast("long") - F.lag(F.col("event_ts").cast("long")).over(w)
    starts = events.withColumn("_new", (gap.isNull() | (gap > GAP_SECONDS)).cast("int"))
    numbered = starts.withColumn("_start_ts", F.when(F.col("_new") == 1, F.col("event_ts")))
    running = w.rowsBetween(Window.unboundedPreceding, Window.currentRow)
    return (
        numbered.withColumn("_start_ts", F.last("_start_ts", ignorenulls=True).over(running))
        .withColumn(
            "session_id",
            F.sha2(F.concat_ws("|", "user_id", F.col("_start_ts").cast("long")), 256).substr(1, 24),
        )
        .withColumn("session_date", F.to_date("_start_ts"))
        .drop("_new", "_start_ts")
    )


def build_sessions(events: DataFrame) -> DataFrame:
    def count_of(kind):
        return F.sum((F.col("event_type") == kind).cast("int"))

    return events.groupBy("session_id", "user_id", "session_date").agg(
        F.min("event_ts").alias("session_start_ts"),
        F.max("event_ts").alias("session_end_ts"),
        F.min_by("device", "event_ts").alias("device"),
        F.count("*").alias("event_count"),
        count_of("product_view").alias("product_views"),
        count_of("add_to_cart").alias("add_to_carts"),
        count_of("checkout_start").alias("checkout_starts"),
        count_of("order_complete").alias("orders_completed"),
        count_of("subscribe").alias("subscribes"),
    )


def build_user_features(sessions: DataFrame) -> DataFrame:
    """One row per user: engagement over their whole history and over the last 28 days."""
    as_of = sessions.agg(F.max("session_date").alias("as_of_date"))
    minutes = (F.unix_timestamp("session_end_ts") - F.unix_timestamp("session_start_ts")) / 60
    recent = F.col("session_date") > F.date_sub("as_of_date", 28)
    return (
        sessions.withColumn("_minutes", minutes)
        .crossJoin(F.broadcast(as_of))
        .groupBy("user_id", "as_of_date")
        .agg(
            F.min("session_date").alias("first_session_date"),
            F.max("session_date").alias("last_session_date"),
            F.count("*").alias("sessions_total"),
            F.sum(recent.cast("int")).alias("sessions_28d"),
            F.countDistinct(F.when(recent, F.col("session_date"))).alias("active_days_28d"),
            F.round(F.avg("_minutes"), 2).alias("avg_session_minutes"),
            F.sum("product_views").alias("product_views_total"),
            F.sum("checkout_starts").alias("checkout_starts_total"),
            F.sum("orders_completed").alias("orders_total"),
        )
        .withColumn("days_since_last_session", F.datediff("as_of_date", "last_session_date"))
    )


def write_delta(df: DataFrame, path: str, replace_from: str | None, replace_to: str | None):
    writer = df.write.format("delta").mode("overwrite").partitionBy("session_date")
    if replace_from:
        writer = writer.option(
            "replaceWhere", f"session_date >= '{replace_from}' AND session_date <= '{replace_to}'"
        )
    else:
        writer = writer.option("overwriteSchema", "true")
    writer.save(path)


def run(spark, raw: str, out: str, ds: str | None = None):
    clicks = spark.read.parquet(f"{raw}/clickstream")
    lo = hi = None
    if ds:
        day = dt.date.fromisoformat(ds)
        lo, hi = str(day - dt.timedelta(days=LATE_DAYS)), ds
        context = str(day - dt.timedelta(days=LATE_DAYS + 1))
        clicks = clicks.where((F.col("dt") >= context) & (F.col("dt") <= ds))
    events = sessionize(clean_events(clicks))
    if ds:
        events = events.where(F.col("session_date").between(lo, hi))
    # Fewer, larger files per date partition.
    write_delta(events.repartition("session_date"), f"{out}/events", lo, hi)

    stored = spark.read.format("delta").load(f"{out}/events")
    if ds:
        stored = stored.where(F.col("session_date").between(lo, hi))
    write_delta(build_sessions(stored).repartition("session_date"), f"{out}/sessions", lo, hi)

    sessions = spark.read.format("delta").load(f"{out}/sessions")
    build_user_features(sessions).coalesce(1).write.format("delta").mode("overwrite").save(
        f"{out}/user_features"
    )


def export_parquet(spark, out: str, export: str):
    """Plain Parquet copies for the warehouse loader (Snowflake COPY INTO, or DuckDB locally)."""
    for name in ("events", "sessions", "user_features"):
        df = spark.read.format("delta").load(f"{out}/{name}")
        df.coalesce(8).write.mode("overwrite").parquet(f"{export}/{name}")
        print(f"{name}: {df.count():,} rows")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="data/lake")
    ap.add_argument("--export", default="data/curated")
    ap.add_argument("--ds", help="landing date to process incrementally (YYYY-MM-DD)")
    args = ap.parse_args()
    session = get_spark()
    session.sparkContext.setLogLevel("ERROR")
    run(session, args.raw, args.out, args.ds)
    export_parquet(session, args.out, args.export)
