"""Write the Power BI source workbook: a small star schema, one Excel table per model table.

An Excel file is used instead of CSVs because it loads in one step and keeps dates and decimals
typed whatever the regional settings of the PC that opens it. Months are written as "M1 January"
so that Power BI keeps them as sortable text and does not turn them into dates.
"""

import json
import os
from pathlib import Path

import duckdb
import pandas as pd
from openpyxl import Workbook
from openpyxl.worksheet.table import Table

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "bi" / "powerbi" / "product_experimentation.xlsx"

QUERIES = {
    "dim_date": """
        select date_day, month_start, strftime(date_day, 'M%-m %B') as month_name
        from marts.dim_date
        where date_day between (select min(session_date) from marts.mart_funnel_daily)
            and (select max(session_date) from marts.mart_funnel_daily)
        order by 1
    """,
    "dim_platform": """
        select * from (values
            ('web_desktop', 'Desktop web', 1), ('web_mobile', 'Mobile web', 2),
            ('ios', 'iOS', 3), ('android', 'Android', 4)
        ) as t (device, platform, platform_order)
    """,
    "fct_experiment_exposures": """
        select user_id, variant, device, first_exposure_date, converted_7d, subscribed_7d,
            round(net_revenue_7d, 2)::double as net_revenue_7d,
            round(checkout_latency_ms, 2) as checkout_latency_ms, ticket_30d, retained_d31_60
        from marts.fct_experiment_exposures
        order by user_id
    """,
    "mart_funnel_steps": """
        select session_date, device,
            unnest(['1 Visit', '2 Cart', '3 Checkout', '4 Order', '5 Subscribe']) as step,
            unnest([visits, carts, checkouts, orders, subscribes])::bigint as sessions
        from marts.mart_funnel_daily
        order by 1, 2, 3
    """,
    "mart_growth_daily": """
        select date_day, dau::int as dau, mau::int as mau, stickiness, new_users::int as new_users,
            orders::int as orders, net_revenue::double as net_revenue
        from marts.mart_growth_daily
        order by 1
    """,
    "mart_cohort_retention": """
        select signup_month, week_number, eligible_users, retention_rate
        from (
            select strftime(cohort_month, 'M%-m %B') as signup_month, week_number, eligible_users,
                retention_rate, max(eligible_users) over (partition by cohort_month) as cohort_size
            from marts.mart_cohort_retention
        )
        -- Only weeks that the whole signup month has completed. Week 0 is always 100%.
        where eligible_users = cohort_size and week_number >= 1
        order by 1, 2
    """,
    "mart_subscription_monthly": """
        select strftime(month_start, 'M%-m %B') as month, tier, active_at_start::int as active_at_start,
            started::int as started, cancelled::int as cancelled, churn_rate,
            ending_mrr::double as ending_mrr
        from marts.mart_subscription_monthly
        where month_start < '2026-08-01'
        order by 1, 2
    """,
}


def guardrail_table():
    g = json.loads((ROOT / "docs" / "results.json").read_text())["guardrails"]
    names = {
        "checkout_latency_ms": "Checkout latency",
        "refund_rate": "Refunded share of orders",
        "ticket_30d": "Users opening a ticket",
        "retained_d31_60": "Users back on days 31-60",
    }
    rows = []
    for i, (key, name) in enumerate(names.items(), 1):
        d, ms = g[key], key == "checkout_latency_ms"
        value = (lambda v: f"{v:,.0f} ms") if ms else (lambda v: f"{v:.1%}")
        delta = (lambda v: f"{v:+,.0f} ms") if ms else (lambda v: f"{100 * v:+.1f} pts")
        limit = d["margin"] * (-1 if key == "retained_d31_60" else 1)
        rows.append(
            {
                "guardrail": f"{i}. {name}",
                "old_checkout": value(d["control"]),
                "new_checkout": value(d["treatment"]),
                "change": delta(d["diff"]),
                "limit": delta(limit),
                "result": "Pass" if d["passes"] else "Fail",
            }
        )
    return pd.DataFrame(rows)


def build_tables():
    db = os.getenv("DUCKDB_PATH", str(ROOT / "data" / "warehouse.duckdb"))
    con = duckdb.connect(db, read_only=True)
    tables = {name: con.execute(sql).df() for name, sql in QUERIES.items()}
    return {**tables, "guardrails": guardrail_table()}


def main():
    wb = Workbook()
    wb.remove(wb.active)
    for name, df in build_tables().items():
        # Sheets get a prefix so the Power BI import window shows which entry is the table.
        ws = wb.create_sheet(f"sheet_{name}"[:31])
        ws.append(list(df.columns))
        dates = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
        for c in dates:
            df[c] = df[c].dt.date
        for row in df.astype(object).where(df.notna(), None).itertuples(index=False):
            ws.append(list(row))
        for c in dates:
            col = df.columns.get_loc(c) + 1
            for (cell,) in ws.iter_rows(min_row=2, min_col=col, max_col=col):
                cell.number_format = "mm-dd-yy"  # Excel's built-in short date, not a custom format
        ws.add_table(Table(displayName=name, ref=ws.dimensions))
        ws.freeze_panes = "A2"
        print(f"{name}: {len(df):,} rows")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)


if __name__ == "__main__":
    main()
