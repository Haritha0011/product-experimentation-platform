"""Load raw and curated Parquet into a local DuckDB file. Mirrors warehouse/load_snowflake.py."""

import argparse
import os
from pathlib import Path

import duckdb

RAW = [
    "users",
    "orders",
    "refunds",
    "support_tickets",
    "subscription_events",
    "experiment_exposures",
]
CURATED = ["events", "sessions", "user_features"]


def load(db: str, data: Path):
    con = duckdb.connect(db)
    con.execute("SET TimeZone = 'UTC'")
    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    for name in RAW + CURATED:
        folder = data / ("raw" if name in RAW else "curated") / name
        rel = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{folder}/*.parquet')").fetchall()
        # Spark writes UTC-adjusted timestamps; store them as plain UTC like Snowflake's NTZ.
        cols = ", ".join(
            f"{c} AT TIME ZONE 'UTC' AS {c}" if t == "TIMESTAMP WITH TIME ZONE" else c
            for c, t, *_ in rel
        )
        con.execute(
            f"CREATE OR REPLACE TABLE raw.{name} AS SELECT {cols}, "
            f"now() AT TIME ZONE 'UTC' AS _loaded_at FROM read_parquet('{folder}/*.parquet')"
        )
        n = con.execute(f"SELECT count(*) FROM raw.{name}").fetchone()[0]
        print(f"raw.{name}: {n:,}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.getenv("DUCKDB_PATH", "data/warehouse.duckdb"))
    ap.add_argument("--data", type=Path, default=Path("data"))
    args = ap.parse_args()
    load(args.db, args.data)
