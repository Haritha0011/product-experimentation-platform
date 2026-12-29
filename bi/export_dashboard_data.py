"""Export the small aggregate tables behind the dashboard from the marts and the stats readout.

The CSVs are also what Power BI or Tableau can open directly before a Snowflake account exists.
"""

import json
import os
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "bi" / "data"

QUERIES = {
    "funnel": """
        with steps as (
            select device, sum(visits) as visits, sum(carts) as carts, sum(checkouts) as checkouts,
                sum(orders) as orders, sum(subscribes) as subscribes
            from marts.mart_funnel_daily
            group by grouping sets ((device), ())
        )
        select coalesce(device, 'all') as device, step, step_order, sessions::bigint as sessions,
            sessions / visits as share_of_visits
        from (
            select device, visits, unnest([1, 2, 3, 4, 5]) as step_order,
                unnest(['Visit', 'Cart', 'Checkout', 'Order', 'Subscribe']) as step,
                unnest([visits, carts, checkouts, orders, subscribes]) as sessions
            from steps
        )
        order by device, step_order
    """,
    "growth_weekly": """
        select date_trunc('week', date_day)::date as week_start, avg(dau)::int as avg_dau,
            max_by(mau, date_day)::int as mau, avg(stickiness) as stickiness,
            sum(orders)::int as orders, sum(net_revenue)::double as net_revenue
        from marts.mart_growth_daily
        group by 1 having count(*) = 7 order by 1
    """,
    "retention": """
        select strftime(cohort_month, '%Y-%m') as cohort_month, week_number, eligible_users,
            retention_rate::double as retention_rate
        from marts.mart_cohort_retention
        -- Drop cohort-weeks where only part of the month has been observed long enough.
        qualify eligible_users = max(eligible_users) over (partition by cohort_month)
        order by 1, 2
    """,
    "subscriptions_monthly": """
        select strftime(month_start, '%Y-%m') as month, tier, active_at_start::int as active_at_start,
            started::int as started, cancelled::int as cancelled, churn_rate::double as churn_rate,
            ending_mrr::double as ending_mrr
        from marts.mart_subscription_monthly
        where month_start < '2026-08-01' order by 1, 2
    """,
}
PLATFORMS = {
    "all": "All platforms",
    "web_desktop": "Desktop web",
    "web_mobile": "Mobile web",
    "ios": "iOS",
    "android": "Android",
    "all_except_android": "All except Android",
}
GUARDRAILS = {
    "checkout_latency_ms": "Checkout latency",
    "refund_rate": "Refunded share of orders",
    "ticket_30d": "Users opening a ticket",
    "retained_d31_60": "Users back on days 31-60",
}


def experiment_rows(r):
    overall = {
        "users": r["srm"]["control"] + r["srm"]["treatment"],
        "conversion": r["converted_7d"]["raw"],
        "latency": r["guardrails"]["checkout_latency_ms"],
        "latency_passes": r["guardrails"]["checkout_latency_ms"]["passes"],
    }
    rows = []
    for key, label in PLATFORMS.items():
        d = overall if key == "all" else r["platforms"][key]
        conv, lat = d["conversion"], d["latency"]
        rows.append(
            {
                "platform": label,
                "users": d["users"],
                "control_conversion": conv["control"],
                "treatment_conversion": conv["treatment"],
                "lift": conv["diff"],
                "lift_low": conv["ci_low"],
                "lift_high": conv["ci_high"],
                "latency_change": lat["relative"],
                "latency_low": lat["ci_low"] / lat["control"],
                "latency_high": lat["ci_high"] / lat["control"],
                "latency_result": "Pass" if d["latency_passes"] else "Fail",
            }
        )
    return rows


def guardrail_rows(r):
    return [
        {
            "guardrail": label,
            **{
                k: r["guardrails"][key][k]
                for k in ("control", "treatment", "diff", "ci_low", "ci_high")
            },
            "margin": r["guardrails"][key]["margin"] * (-1 if key == "retained_d31_60" else 1),
            "result": "Pass" if r["guardrails"][key]["passes"] else "Fail",
        }
        for key, label in GUARDRAILS.items()
    ]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(
        os.getenv("DUCKDB_PATH", str(ROOT / "data/warehouse.duckdb")), read_only=True
    )
    tables = {name: con.execute(sql).df() for name, sql in QUERIES.items()}
    r = json.loads((ROOT / "docs" / "results.json").read_text())
    tables["experiment"] = pd.DataFrame(experiment_rows(r))
    tables["guardrails"] = pd.DataFrame(guardrail_rows(r))
    did = r["loyalty_did"]
    es = pd.DataFrame(r["event_study"])
    tables["loyalty_event_study"] = es.rename(columns={"coef": "log_diff"})
    tables["loyalty_summary"] = pd.DataFrame(
        [{k: did[k] for k in ("relative_lift", "ci_low", "ci_high", "permutation_p", "pretrend_p")}]
    )
    for name, df in tables.items():
        df.to_csv(OUT / f"{name}.csv", index=False)
        print(f"{name}: {len(df)} rows")


if __name__ == "__main__":
    main()
