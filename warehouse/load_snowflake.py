"""Load the S3 landing zone into Snowflake RAW tables. Counterpart of load_duckdb.py.

Each table is rebuilt into a staging table and swapped in, so readers never see a half-loaded
table. Needs `pip install snowflake-connector-python` and the SNOWFLAKE_* environment variables.
"""

import os

COLUMNS = {
    "users": "user_id signup_ts state acquisition_channel primary_device",
    "orders": "order_id user_id order_ts item_amount discount_amount freight_amount payment_type "
    "order_status device",
    "refunds": "refund_id order_id refund_ts refund_amount",
    "support_tickets": "ticket_id user_id created_ts category",
    "subscription_events": "subscription_id user_id event_ts event_type tier monthly_price",
    "experiment_exposures": "exposure_id experiment_name user_id variant exposure_ts device",
    "events": "event_id user_id event_ts:timestamp_ntz event_type device latency_ms:integer "
    "event_date:date session_id session_date:date",
    "sessions": "session_id user_id session_date:date session_start_ts:timestamp_ntz "
    "session_end_ts:timestamp_ntz device event_count:integer product_views:integer "
    "add_to_carts:integer checkout_starts:integer orders_completed:integer subscribes:integer",
    "user_features": "user_id as_of_date:date first_session_date:date last_session_date:date "
    "sessions_total:integer sessions_28d:integer active_days_28d:integer "
    "avg_session_minutes:float product_views_total:integer checkout_starts_total:integer "
    "orders_total:integer days_since_last_session:integer",
}
CURATED = {"events", "sessions", "user_features"}


def statements(table: str) -> list[str]:
    cols = [c.partition(":")[::2] for c in COLUMNS[table].split()]
    ddl = ", ".join(f"{name} {kind or 'varchar'}" for name, kind in cols)
    folder = "curated" if table in CURATED else "raw"
    return [
        f"create or replace table raw.{table}__load ({ddl}, "
        "_loaded_at timestamp_ntz default sysdate())",
        f"copy into raw.{table}__load ({', '.join(n for n, _ in cols)}) "
        f"from (select {', '.join(f'$1:{n}::{k or "varchar"}' for n, k in cols)} "
        f"from @raw.landing/{folder}/{table}/) pattern = '.*[.]parquet' on_error = abort_statement",
        f"create table if not exists raw.{table} like raw.{table}__load",
        f"alter table raw.{table}__load swap with raw.{table}",
        f"drop table raw.{table}__load",
    ]


def main():
    import snowflake.connector

    con = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
        role=os.getenv("SNOWFLAKE_ROLE", "TRANSFORMER"),
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE", "TRANSFORM_WH"),
        database=os.getenv("SNOWFLAKE_DATABASE", "PRODUCT_ANALYTICS"),
        session_parameters={"TIMEZONE": "UTC"},
    )
    with con.cursor() as cur:
        for table in COLUMNS:
            for sql in statements(table):
                cur.execute(sql)
            print(
                f"raw.{table}: {cur.execute(f'select count(*) from raw.{table}').fetchone()[0]:,}"
            )


if __name__ == "__main__":
    main()
