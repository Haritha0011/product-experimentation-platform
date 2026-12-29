"""Simulate the raw landing zone of a subscription e-commerce app.

State mix, basket values, payment mix, freight and time-of-day come from real Olist orders
(config/olist_calibration.json). Everything behavioural (visits, funnel, subscriptions, the
checkout experiment, the loyalty perk) is synthetic, with effects set in config/simulation.json.

Raw files are deliberately messy: string-typed columns, duplicate events, events that arrive
one or two days late, bot traffic, and no session id.

Usage: python ingestion/generate_raw.py --out data/raw [--users 220000]
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
DEVICES = np.array(["web_desktop", "web_mobile", "ios", "android"])
DEVICE_SHARE = [0.27, 0.23, 0.15, 0.35]
BASE_LATENCY = np.array([620.0, 900.0, 750.0, 980.0])
EVENTS = np.array(
    ["page_view", "product_view", "add_to_cart", "checkout_start", "order_complete", "subscribe"]
)
TIERS = np.array(["basic", "plus", "premium"])
TIER_PRICE = np.array([9.90, 19.90, 34.90])
TIER_CHURN = np.array([0.16, 0.11, 0.08])
DAY = 86_400


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def assign_variant(user_ids, salt):
    """Deterministic 50/50 hash split, the way a production assignment service does it."""
    buckets = [
        int(hashlib.sha256(f"{salt}:{u}".encode()).hexdigest()[:8], 16) % 10_000 for u in user_ids
    ]
    return (np.array(buckets) < 5_000).astype(np.int8)


def fmt_ts(epoch_seconds):
    return pd.Series(pd.to_datetime(np.asarray(epoch_seconds), unit="s")).dt.strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def ids(prefix, n, width=9):
    return pd.Series(np.arange(1, n + 1)).astype(str).str.zfill(width).radd(prefix)


def simulate(cfg, cal, n_users):
    rng = np.random.default_rng(cfg["seed"])
    start = pd.Timestamp(cfg["start_date"])
    n_days = (pd.Timestamp(cfg["end_date"]) - start).days + 1
    t0 = int(start.timestamp())
    exp, perk = cfg["experiment"], cfg["loyalty_perk"]

    def day_no(value):
        return (pd.Timestamp(value) - start).days

    exp_start, enrol_end, exp_end = (
        day_no(exp[k]) for k in ("start_date", "enrol_end_date", "end_date")
    )
    perk_start = day_no(perk["launch_date"])

    # ---- users ---------------------------------------------------------------------------
    states = np.array(list(cal["state_share"]))
    share = np.array(list(cal["state_share"].values()))
    state = rng.choice(len(states), n_users, p=share / share.sum())
    user_id = np.array([f"U{i:07d}" for i in range(1, n_users + 1)])
    existing = rng.random(n_users) < 0.45
    signup = np.where(existing, -rng.integers(1, 366, n_users), rng.integers(0, n_days, n_users))
    device = rng.choice(4, n_users, p=DEVICE_SHARE)
    channel = rng.choice(
        ["organic", "paid_search", "social", "referral", "email"],
        n_users,
        p=[0.38, 0.27, 0.19, 0.10, 0.06],
    )
    rate = rng.gamma(1.2, 0.115 / 1.2, n_users)
    propensity = rng.normal(0, 1, n_users)
    sd = cal["log_price_sd"]
    basket = rng.normal(0, sd * 0.75, n_users)
    log_price = np.array([cal["state_log_price_mean"][s] for s in states])[state]
    freight = np.array([cal["state_freight_median"][s] for s in states])[state]
    short_lived = ~existing & (rng.random(n_users) < 0.35)
    lifetime = np.where(short_lived, rng.exponential(10, n_users), rng.exponential(160, n_users))
    last_day = np.maximum(signup, 0) + lifetime
    treated = assign_variant(user_id, exp["salt"])
    perk_user = np.isin(states, perk["states"])[state]
    exp_logit = np.array([exp["true_order_logit_effect"][d] for d in DEVICES])
    exp_latency = np.array([exp["true_latency_multiplier"][d] for d in DEVICES])

    tier = np.full(n_users, -1)
    sub_id = np.zeros(n_users, dtype=np.int64)
    renew_day = np.full(n_users, -1)
    n_subs = 0
    hours = np.array(cal["hour_share"]) / sum(cal["hour_share"])
    pay_types = list(cal["payment_mix"])
    pay_p = np.array(list(cal["payment_mix"].values()))

    ev, orders, sub_events, exposures, truth, perk_truth = [], [], [], [], [], []

    # ---- daily loop ----------------------------------------------------------------------
    for d in range(n_days):
        week = d / 7
        season = 1 + 0.06 * np.sin(2 * np.pi * week / 26)
        season *= 1 + 0.18 * np.exp(-(((d - day_no("2026-05-08")) / 4) ** 2))  # Mother's Day
        season *= 1 + 0.15 * np.exp(-(((d - day_no("2026-06-10")) / 4) ** 2))  # Dia dos Namorados
        season *= cal["dow_index"][d % 7]

        # renewals and cancellations due today
        due = np.flatnonzero(renew_day == d)
        if due.size:
            hazard = TIER_CHURN[tier[due]] + 0.30 * (last_day[due] < d)
            churned = rng.random(due.size) < hazard
            ts = t0 + d * DAY + rng.integers(0, 6 * 3600, due.size)
            action = np.where(churned, "cancelled", "renewed")
            sub_events.append((sub_id[due], due, ts, action, tier[due].copy()))
            renew_day[due] = np.where(churned, -1, d + 30)
            tier[due[churned]] = -1

        active = (signup <= d) & (last_day >= d)
        perk_on = perk_user & (d >= perk_start)
        lam = rate * season * active * np.where(tier >= 0, 1.35, 1.0)
        lam *= np.where(perk_on, perk["true_visit_rate_multiplier"], 1.0)
        n_sess = np.minimum(rng.poisson(lam), 4)
        n_sess[signup == d] = np.maximum(n_sess[signup == d], 1)
        u = np.repeat(np.arange(n_users), n_sess)
        m = u.size
        begin = t0 + d * DAY + rng.choice(24, m, p=hours) * 3600 + rng.integers(0, 3600, m)
        dev = np.where(rng.random(m) < 0.88, device[u], rng.choice(4, m, p=DEVICE_SHARE))

        # funnel
        views = rng.geometric(0.40, m)
        cart = rng.random(m) < sigmoid(-0.95 + 0.45 * propensity[u])
        checkout = cart & (rng.random(m) < 0.62)
        in_test = checkout & (exp_start <= d <= exp_end)
        base = 0.45 + 0.60 * propensity[u]
        base_perk = base + perk["true_order_logit_effect"] * perk_on[u]
        p0, p1 = sigmoid(base_perk), sigmoid(base_perk + exp_logit[dev])
        shock = rng.random(m)
        in_treatment = in_test & (treated[u] == 1)
        order = checkout & (shock < np.where(in_treatment, p1, p0))
        p_sub = sigmoid(
            -2.7 + 0.35 * propensity[u] + exp["true_subscribe_logit_effect"] * in_treatment
        )
        subscribe = order & (tier[u] < 0) & (rng.random(m) < p_sub)
        dup_sub = pd.Series(u[subscribe]).duplicated().to_numpy()
        subscribe[np.flatnonzero(subscribe)[dup_sub]] = False

        # expand sessions to events
        stages = cart.astype(int) + checkout + order + subscribe
        n_ev = 1 + views + stages
        s = np.repeat(np.arange(m), n_ev)
        first = np.repeat(np.cumsum(n_ev) - n_ev, n_ev)
        pos = np.arange(s.size) - first
        kind = np.where(pos == 0, 0, np.where(pos <= views[s], 1, pos - views[s] + 1))
        gap = np.minimum(rng.lognormal(np.log(35), 1.0, s.size), 1500)
        gap[pos == 0] = 0
        idle = (rng.random(m) < 0.03) & (n_ev > 2)
        idle_pos = 1 + (rng.random(m) * (n_ev - 1)).astype(int)
        gap += np.where(idle[s] & (pos == idle_pos[s]), rng.uniform(2100, 5400, s.size), 0)
        elapsed = np.cumsum(gap)
        ts = begin[s] + (elapsed - elapsed[first]).astype(np.int64)
        latency = BASE_LATENCY[dev[s]] * rng.lognormal(0, 0.35, s.size)
        latency *= np.where(in_treatment[s] & (kind >= 3), exp_latency[dev[s]], 1.0)
        ev.append((u[s], ts, kind.astype(np.int8), dev[s].astype(np.int8), latency))

        session_first = np.cumsum(n_ev) - n_ev

        def event_ts(stage, mask, ts=ts, first_idx=session_first, views=views):
            return ts[(first_idx + views + stage)[mask]]

        chk_ts = event_ts(2, in_test)
        exposures.append((u[in_test], chk_ts, dev[in_test]))
        truth.append((u[in_test], chk_ts, shock[in_test], p0[in_test], p1[in_test]))
        pk = checkout & perk_on[u]
        perk_truth.append((sigmoid(base[pk]).sum(), sigmoid(base_perk[pk]).sum()))

        # orders
        o = np.flatnonzero(order)
        price = np.exp(log_price[u[o]] + basket[u[o]] + rng.normal(0, sd * 0.66, o.size))
        member = tier[u[o]] >= 0
        orders.append(
            (
                u[o],
                event_ts(3, order),
                price,
                np.where(member, 0.10 * price, 0.0),
                np.where(member, 0.0, freight[u[o]] * rng.lognormal(0, 0.25, o.size)),
                rng.choice(len(pay_types), o.size, p=pay_p / pay_p.sum()),
                rng.random(o.size) < 0.02,
                dev[o],
            )
        )

        # new subscriptions
        new = u[subscribe]
        if new.size:
            tier[new] = rng.choice(3, new.size, p=[0.5, 0.33, 0.17])
            sub_id[new] = np.arange(n_subs + 1, n_subs + new.size + 1)
            n_subs += new.size
            renew_day[new] = d + 30
            last_day[new] += rng.exponential(60, new.size)
            when = event_ts(4, subscribe)
            sub_events.append((sub_id[new], new, when, np.full(new.size, "started"), tier[new]))

    def stack(rows):
        return [np.concatenate(c) for c in zip(*rows, strict=True)]

    # Drop the few actions that run past midnight on the last day, in every table alike.
    data_end = t0 + n_days * DAY

    def closed(rows, ts_col):
        cols = stack(rows)
        keep = cols[ts_col] < data_end
        return [c[keep] for c in cols]

    # ---- ground truth, kept away from the pipeline ---------------------------------------
    tu, tts, shock, p0, p1 = stack(truth)
    td = pd.DataFrame({"u": tu, "ts": tts, "y0": shock < p0, "y1": shock < p1})
    td["first_ts"] = td.groupby("u")["ts"].transform("min")
    enrolled = td["first_ts"] < t0 + (enrol_end + 1) * DAY
    td = td[enrolled & (td["ts"] < td["first_ts"] + 7 * DAY)]
    per_user = td.groupby("u")[["y0", "y1"]].max().mean()
    e0, e1 = np.sum(perk_truth, axis=0)
    ground_truth = {
        "experiment_conversion_control": float(per_user["y0"]),
        "experiment_conversion_treatment": float(per_user["y1"]),
        "experiment_absolute_lift": float(per_user["y1"] - per_user["y0"]),
        "experiment_relative_lift": float(per_user["y1"] / per_user["y0"] - 1),
        "loyalty_order_rate_relative_lift": float(perk["true_visit_rate_multiplier"] * e1 / e0 - 1),
    }

    # ---- tables --------------------------------------------------------------------------
    signup_ts = t0 + signup * DAY + rng.integers(0, DAY, n_users)
    users = pd.DataFrame(
        {
            "user_id": user_id,
            "signup_ts": fmt_ts(signup_ts),
            "state": states[state],
            "acquisition_channel": channel,
            "primary_device": DEVICES[device],
        }
    )
    ou, ots, price, disc, frt, pay, cancelled, odev = closed(orders, 1)
    n_o = ou.size
    order_id = ids("O", n_o)
    order_df = pd.DataFrame(
        {
            "order_id": order_id,
            "user_id": user_id[ou],
            "order_ts": fmt_ts(ots),
            "item_amount": np.char.mod("%.2f", price),
            "discount_amount": np.char.mod("%.2f", disc),
            "freight_amount": np.char.mod("%.2f", frt),
            "payment_type": np.array(pay_types)[pay],
            "order_status": np.where(cancelled, "cancelled", "completed"),
            "device": DEVICES[odev],
        }
    )
    refunded = ~cancelled & (rng.random(n_o) < 0.035)
    r_ts = ots[refunded] + (rng.gamma(2, 5, refunded.sum()) * DAY).astype(np.int64)
    keep = r_ts < data_end
    paid = np.round(price, 2) - np.round(disc, 2)
    refunds = pd.DataFrame(
        {
            "refund_id": ids("R", keep.sum()),
            "order_id": order_id[refunded].to_numpy()[keep],
            "refund_ts": fmt_ts(r_ts[keep]),
            "refund_amount": np.char.mod("%.2f", paid[refunded][keep]),
        }
    )
    has_ticket = rng.random(n_o) < 0.045
    k_ts = ots[has_ticket] + (rng.exponential(4, has_ticket.sum()) * DAY).astype(np.int64)
    keep = k_ts < data_end
    tickets = pd.DataFrame(
        {
            "ticket_id": ids("T", keep.sum()),
            "user_id": user_id[ou[has_ticket][keep]],
            "created_ts": fmt_ts(k_ts[keep]),
            "category": rng.choice(
                ["delivery", "payment", "refund", "account"], keep.sum(), p=[0.5, 0.2, 0.2, 0.1]
            ),
        }
    )
    sid, su, sts, action, stier = closed(sub_events, 2)
    subs = pd.DataFrame(
        {
            "subscription_id": pd.Series(sid).astype(str).str.zfill(8).radd("S"),
            "user_id": user_id[su],
            "event_ts": fmt_ts(sts),
            "event_type": action,
            "tier": TIERS[stier],
            "monthly_price": np.char.mod("%.2f", TIER_PRICE[stier]),
        }
    )
    xu, xts, xdev = stack(exposures)
    exposure_df = pd.DataFrame(
        {
            "exposure_id": ids("X", xu.size),
            "experiment_name": exp["name"],
            "user_id": user_id[xu],
            "variant": np.where(treated[xu] == 1, "treatment", "control"),
            "exposure_ts": fmt_ts(xts),
            "device": DEVICES[xdev],
        }
    )
    tables = {
        "users": users,
        "orders": order_df,
        "refunds": refunds,
        "support_tickets": tickets,
        "subscription_events": subs,
        "experiment_exposures": exposure_df,
    }
    return tables, closed(ev, 1), user_id, ground_truth, rng, t0, n_days


def add_mess(events, user_id, rng, t0, n_days):
    """Add bots, duplicate deliveries and late arrivals; return columns plus landing day."""
    eu, ts, kind, dev, latency = events
    n_bots = max(3, len(user_id) // 6000)
    per_bot = 1500
    b = np.repeat(np.arange(n_bots), per_bot)
    bot_ts = t0 + rng.integers(0, n_days, n_bots)[b] * DAY + rng.integers(0, DAY, b.size)
    names = np.concatenate([user_id, [f"BOT{i:05d}" for i in range(n_bots)]])
    eu = np.concatenate([eu, len(user_id) + b])
    ts = np.concatenate([ts, bot_ts])
    kind = np.concatenate([kind, np.ones(b.size, np.int8)])
    dev = np.concatenate([dev, np.zeros(b.size, np.int8)])
    latency = np.concatenate([latency, np.full(b.size, 120.0)])

    n = eu.size
    late = rng.choice(3, n, p=[0.987, 0.010, 0.003])
    eid = np.arange(1, n + 1)
    dup = rng.choice(n, int(n * 0.004), replace=False)
    idx = np.concatenate([np.arange(n), dup])
    landed = (ts[idx] - t0) // DAY + late[idx]
    return names, eu[idx], ts[idx], kind[idx], dev[idx], latency[idx], eid[idx], landed


def write_clickstream(out, cols, t0):
    names, eu, ts, kind, dev, latency, eid, landed = cols
    order = np.argsort(landed, kind="stable")
    bounds = np.searchsorted(landed[order], np.arange(landed.max() + 2))
    names, kinds, devs = pa.array(names), pa.array(EVENTS), pa.array(DEVICES)
    for d in range(landed.max() + 1):
        i = order[bounds[d] : bounds[d + 1]]
        if not i.size:
            continue
        table = pa.table(
            {
                "event_id": pc.binary_join_element_wise(
                    "E", pc.utf8_lpad(pa.array(eid[i]).cast(pa.string()), 10, "0"), ""
                ),
                "user_id": names.take(pa.array(eu[i])),
                "event_ts": pc.strftime(
                    pa.array(ts[i]).cast(pa.timestamp("s")), format="%Y-%m-%dT%H:%M:%SZ"
                ),
                "event_type": kinds.take(pa.array(kind[i])),
                "device": devs.take(pa.array(dev[i])),
                "latency_ms": pa.array(np.round(latency[i]).astype(np.int32)).cast(pa.string()),
            }
        )
        day = pd.Timestamp(t0 + d * DAY, unit="s").date().isoformat()
        part = out / "clickstream" / f"dt={day}"
        part.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, part / "part-000.parquet")
    return len(eid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "data" / "raw")
    ap.add_argument("--users", type=int)
    args = ap.parse_args()
    cfg = json.loads((ROOT / "config" / "simulation.json").read_text())
    cal = json.loads((ROOT / "config" / "olist_calibration.json").read_text())

    tables, events, user_id, truth, rng, t0, n_days = simulate(
        cfg, cal, args.users or cfg["n_users"]
    )
    counts = {
        "clickstream": write_clickstream(args.out, add_mess(events, user_id, rng, t0, n_days), t0)
    }
    for name, df in tables.items():
        path = args.out / name
        path.mkdir(parents=True, exist_ok=True)
        df.to_parquet(path / "part-000.parquet", index=False)
        counts[name] = len(df)
    (args.out.parent / "ground_truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    counts["total"] = sum(counts.values())
    print(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
