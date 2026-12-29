import datetime as dt

import pytest
from pyspark.sql import Row

from sessionize import BOT_EVENTS_PER_DAY, clean_events, get_spark, run, sessionize


@pytest.fixture(scope="session")
def spark():
    session = get_spark("tests")
    session.sparkContext.setLogLevel("ERROR")
    session.conf.set("spark.sql.shuffle.partitions", "2")
    yield session
    session.stop()


def event(i, user, ts, kind="page_view", landed=None):
    return Row(
        event_id=f"E{i}",
        user_id=user,
        event_ts=ts,
        event_type=kind,
        device="ios",
        latency_ms="100",
        dt=landed or ts[:10],
    )


def session_sizes(df):
    return sorted(r["count"] for r in df.groupBy("session_id").count().collect())


def test_gap_of_exactly_30_minutes_stays_in_session(spark):
    raw = spark.createDataFrame(
        [
            event(1, "a", "2026-01-05T10:00:00Z"),
            event(2, "a", "2026-01-05T10:30:00Z"),
            event(3, "a", "2026-01-05T11:00:01Z"),
            event(4, "b", "2026-01-05T11:00:00Z"),
        ]
    )
    assert session_sizes(sessionize(clean_events(raw))) == [1, 1, 2]


def test_duplicates_and_bots_are_removed(spark):
    rows = [event(1, "a", "2026-01-05T10:00:00Z")] * 3
    rows += [
        event(100 + i, "bot", f"2026-01-05T{i // 60:02d}:{i % 60:02d}:00Z")
        for i in range(BOT_EVENTS_PER_DAY + 1)
    ]
    out = clean_events(spark.createDataFrame(rows)).collect()
    assert [r.user_id for r in out] == ["a"]


def test_incremental_run_matches_full_rebuild(spark, tmp_path):
    """Covers a session that crosses midnight and an event that lands two days late."""
    rows, i = [], 0
    for d in range(5, 11):
        for user in "abc":
            for minute in (0, 10, 55):
                i += 1
                rows.append(event(i, user, f"2026-01-{d:02d}T12:{minute:02d}:00Z"))
    rows += [
        event(900, "a", "2026-01-08T23:50:00Z"),
        event(901, "a", "2026-01-09T00:05:00Z"),
        event(902, "b", "2026-01-08T12:20:00Z", landed="2026-01-10"),
    ]
    raw = str(tmp_path / "raw")
    spark.createDataFrame(rows).write.partitionBy("dt").parquet(f"{raw}/clickstream")

    full, inc = str(tmp_path / "full"), str(tmp_path / "inc")
    run(spark, raw, full)
    # First load holds only what had landed by the 7th, then one run per day.
    early = str(tmp_path / "early")
    spark.read.parquet(f"{raw}/clickstream").where("dt <= '2026-01-07'").write.partitionBy(
        "dt"
    ).parquet(f"{early}/clickstream")
    run(spark, early, inc)
    for d in (8, 9, 10):
        run(spark, raw, inc, str(dt.date(2026, 1, d)))

    for table in ("events", "sessions", "user_features"):
        a = spark.read.format("delta").load(f"{full}/{table}")
        b = spark.read.format("delta").load(f"{inc}/{table}").select(a.columns)
        assert a.exceptAll(b).count() == 0 and b.exceptAll(a).count() == 0, table
