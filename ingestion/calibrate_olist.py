"""Distil the public Olist dataset into the small set of parameters the simulator needs.

Usage: python ingestion/calibrate_olist.py <olist datasets dir>
Source: https://github.com/olist/work-at-olist-data (MIT licence)
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "config" / "olist_calibration.json"


def calibrate(src: Path) -> dict:
    orders = pd.read_csv(src / "olist_orders_dataset.csv", parse_dates=["order_purchase_timestamp"])
    customers = pd.read_csv(src / "olist_customers_dataset.csv")
    items = pd.read_csv(src / "olist_order_items_dataset.csv")
    payments = pd.read_csv(src / "olist_order_payments_dataset.csv")

    basket = items.groupby("order_id")[["price", "freight_value"]].sum().query("price > 0")
    df = orders.merge(customers, on="customer_id").merge(
        basket, left_on="order_id", right_index=True
    )
    df["log_price"] = np.log(df["price"])
    ts = df["order_purchase_timestamp"].dt

    main_pay = payments.sort_values("payment_value").groupby("order_id").tail(1)
    pay = main_pay.loc[main_pay["payment_type"] != "not_defined", "payment_type"]
    by_state = df.groupby("customer_state")

    return {
        "source": "https://github.com/olist/work-at-olist-data",
        "orders_used": int(len(df)),
        "state_share": (by_state.size() / len(df)).round(6).to_dict(),
        "state_log_price_mean": by_state["log_price"].mean().round(4).to_dict(),
        "log_price_sd": round(float(df["log_price"].std()), 4),
        "state_freight_median": by_state["freight_value"].median().round(2).to_dict(),
        "payment_mix": pay.value_counts(normalize=True).round(4).to_dict(),
        "hour_share": (ts.hour.value_counts(normalize=True).sort_index().round(5).tolist()),
        "dow_index": (ts.day_of_week.value_counts(normalize=True).sort_index() * 7)
        .round(4)
        .tolist(),
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(calibrate(Path(sys.argv[1])), indent=2) + "\n")
    print(f"wrote {OUT}")
