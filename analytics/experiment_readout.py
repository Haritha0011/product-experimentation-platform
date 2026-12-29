# ---
# jupyter:
#   jupytext:
#     text_representation:
#       extension: .py
#       format_name: percent
#   kernelspec:
#     display_name: Python 3
#     language: python
#     name: python3
# ---

# %% [markdown]
# # Checkout redesign and loyalty perk: statistical readout
#
# Data comes from the dbt marts. The design, margins and decision rule are in
# `docs/experiment_design.md`. User behaviour is simulated, so the last section can compare the
# estimates with the effects that were built in.

# %%
import json
import os
import sys
from pathlib import Path

ROOT = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "config").is_dir())
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats as sps  # noqa: E402

from analytics import stats as st  # noqa: E402

DB = os.getenv("DUCKDB_PATH", str(ROOT / "data" / "warehouse.duckdb"))
FIG = ROOT / "docs" / "figures"
FIG.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(DB, read_only=True)
con.execute("SET TimeZone = 'UTC'")

BLUE, GREY, INK, MUTED = "#2a78d6", "#898781", "#0b0b0b", "#52514e"
plt.rcParams.update(
    {
        "figure.dpi": 130,
        "font.size": 10,
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "axes.edgecolor": "#c3c2b7",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titlelocation": "left",
        "axes.titleweight": "bold",
    }
)
results = {}

# %% [markdown]
# ## 1. Power, using pre-experiment data only
#
# The baseline replays the experiment's own trigger and 7-day window on the five weeks starting
# 23 February, before anyone was exposed.

# %%
baseline = (
    con.execute(
        """
    with first_checkout as (
        select user_id, min(first_checkout_ts) as ts
        from (
            select user_id, min(event_ts) as first_checkout_ts
            from staging.stg_events
            where event_type = 'checkout_start'
              and event_ts >= '2026-02-23' and event_ts < '2026-03-30'
            group by user_id
        ) group by user_id
    )
    select
        count(*) as users,
        avg((exists (
            select 1 from marts.fct_orders o
            where o.user_id = f.user_id and o.order_ts >= f.ts
              and o.order_ts < f.ts + interval 7 day
        ))::int) as conversion
    from first_checkout f
    """
    )
    .df()
    .iloc[0]
)
n_expected = int(baseline["users"] // 2)
n_required = st.required_n_per_arm(baseline["conversion"], 0.02)
mde = st.achievable_mde(baseline["conversion"], n_expected)
results["power"] = {
    "baseline_conversion": float(baseline["conversion"]),
    "expected_n_per_arm": n_expected,
    "required_n_per_arm_for_2pct": n_required,
    "mde_absolute": float(mde),
    "mde_relative": float(mde / baseline["conversion"]),
}
pd.Series(results["power"])

# %% [markdown]
# ## 2. Load the experiment and check the split

# %%
df = con.execute("select * from marts.fct_experiment_exposures order by user_id").df()
df["is_treatment"] = (df["variant"] == "treatment").astype(int)
COVARIATES = ["pre_orders_56d", "pre_revenue_56d", "pre_sessions_56d", "has_history"]
df["has_history"] = (df["pre_sessions_56d"] > 0).astype(int)
numeric = ["net_revenue_7d", "orders_7d", "refunded_orders_7d", *COVARIATES]
df[numeric] = df[numeric].astype(float)
control, treatment = df[df["is_treatment"] == 0], df[df["is_treatment"] == 1]

chi2, srm_p = st.srm_test(len(control), len(treatment))
results["srm"] = {
    "control": len(control),
    "treatment": len(treatment),
    "chi2": chi2,
    "p_value": srm_p,
}
balance = pd.DataFrame(
    {
        c: {
            "control": control[c].mean(),
            "treatment": treatment[c].mean(),
            "std_diff": (treatment[c].mean() - control[c].mean()) / df[c].std(),
        }
        for c in COVARIATES
    }
).T
print(f"SRM p = {srm_p:.3f} ({'OK' if srm_p > 0.001 else 'STOP: the split is broken'})")
balance

# %% [markdown]
# **A/A check.** Splitting the control arm at random 2,000 times should give p < 0.05 about 5% of
# the time. If not, the test itself is miscalibrated.

# %%
rng = np.random.default_rng(11)
y = control["converted_7d"].to_numpy(float)
hits = 0
for _ in range(2000):
    mask = rng.random(y.size) < 0.5
    hits += st.diff_in_means(y[mask], y[~mask]).p_value < 0.05
results["aa_false_positive_rate"] = hits / 2000
print(f"A/A false positive rate: {hits / 2000:.1%}")

# %% [markdown]
# ## 3. Conversion, subscriptions and revenue, with and without CUPED

# %%
METRICS = {
    "converted_7d": "Placed an order (7d)",
    "subscribed_7d": "Subscribed (7d)",
    "net_revenue_7d": "Net revenue per user (7d, BRL)",
}
rows = []
for m, label in METRICS.items():
    raw = st.diff_in_means(control[m], treatment[m], m)
    adj, reduction = st.cuped(df, m, COVARIATES)
    results[m] = {"raw": raw.as_dict(), "cuped": adj.as_dict(), "variance_reduction": reduction}
    for kind, e in (("raw", raw), ("CUPED", adj)):
        rows.append(
            [
                label,
                kind,
                e.control,
                e.treatment,
                e.diff,
                e.ci_low,
                e.ci_high,
                e.relative,
                e.p_value,
            ]
        )
secondary = ["subscribed_7d", "net_revenue_7d"]
for m, p in zip(
    secondary, st.holm([results[m]["cuped"]["p_value"] for m in secondary]), strict=True
):
    results[m]["holm_p"] = float(p)
print({m: round(results[m]["holm_p"], 4) for m in secondary})
print({m: f"{results[m]['variance_reduction']:.1%} variance removed" for m in METRICS})
pd.DataFrame(
    rows,
    columns=[
        "metric",
        "estimate",
        "control",
        "treatment",
        "diff",
        "ci_low",
        "ci_high",
        "relative",
        "p",
    ],
).round(4)

# %% [markdown]
# CUPED removes little variance here. Everyone in the test has already reached checkout, and past
# spend says little about whether *this* checkout completes. It helps revenue more, because
# basket size is a stable trait of a user.

# %% [markdown]
# ## 4. Guardrails

# %%
latency_margin = 0.05 * control["checkout_latency_ms"].mean()
guardrails = {
    "checkout_latency_ms": (
        st.diff_in_means(
            control["checkout_latency_ms"], treatment["checkout_latency_ms"], "latency"
        ),
        latency_margin,
        True,
    ),
    "refund_rate": (
        st.ratio_metric(
            control["refunded_orders_7d"],
            control["orders_7d"],
            treatment["refunded_orders_7d"],
            treatment["orders_7d"],
            "refund_rate",
        ),
        0.005,
        True,
    ),
    "ticket_30d": (
        st.diff_in_means(control["ticket_30d"], treatment["ticket_30d"], "tickets"),
        0.005,
        True,
    ),
    "retained_d31_60": (
        st.diff_in_means(control["retained_d31_60"], treatment["retained_d31_60"], "retention"),
        0.010,
        False,
    ),
}
results["guardrails"] = {
    k: {**e.as_dict(), "margin": float(m), "passes": bool(st.non_inferior(e, m, worse))}
    for k, (e, m, worse) in guardrails.items()
}
pd.DataFrame(results["guardrails"]).T[
    ["control", "treatment", "diff", "ci_low", "ci_high", "margin", "passes"]
]

# %% [markdown]
# Latency fails. The next section shows where it comes from.

# %% [markdown]
# ## 5. By platform

# %%
NAMES = {
    "web_desktop": "Desktop web",
    "web_mobile": "Mobile web",
    "ios": "iOS",
    "android": "Android",
}


def readout(g):
    c, t = g[g["is_treatment"] == 0], g[g["is_treatment"] == 1]
    conv = st.diff_in_means(c["converted_7d"], t["converted_7d"], "conversion")
    lat = st.diff_in_means(c["checkout_latency_ms"], t["checkout_latency_ms"], "latency")
    return {
        "users": len(g),
        "conversion": conv.as_dict(),
        "latency": lat.as_dict(),
        "latency_passes": bool(st.non_inferior(lat, 0.05 * lat.control)),
    }


platforms = {k: readout(df[df["device"] == k]) for k in NAMES}
for k, p in zip(
    NAMES, st.holm([platforms[k]["conversion"]["p_value"] for k in NAMES]), strict=True
):
    platforms[k]["holm_p"] = float(p)
platforms["all_except_android"] = readout(df[df["device"] != "android"])
results["platforms"] = platforms

a, b = platforms["all_except_android"]["conversion"], platforms["android"]["conversion"]
z = (a["diff"] - b["diff"]) / np.hypot(a["se"], b["se"])
results["android_interaction"] = {
    "diff_in_lift": a["diff"] - b["diff"],
    "p_value": float(2 * sps.norm.sf(abs(z))),
}
print(results["android_interaction"])
pd.DataFrame(
    {
        k: {
            "users": v["users"],
            "conv_lift_pts": 100 * v["conversion"]["diff"],
            "ci_low": 100 * v["conversion"]["ci_low"],
            "ci_high": 100 * v["conversion"]["ci_high"],
            "holm_p": v.get("holm_p"),
            "latency_change": v["latency"]["relative"],
            "latency_upper": v["latency"]["ci_high"] / v["latency"]["control"],
            "latency_passes": v["latency_passes"],
        }
        for k, v in platforms.items()
    }
).T

# %%
fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.1), sharey=True)
keys = list(NAMES)[::-1]
for ax, field, scale in ((axes[0], "conversion", None), (axes[1], "latency", "rel")):
    for i, k in enumerate(keys):
        e = platforms[k][field]
        div = e["control"] if scale else 1
        lo, mid, hi = (100 * e[c] / div for c in ("ci_low", "diff", "ci_high"))
        ax.plot([lo, hi], [i, i], color=BLUE, lw=2)
        ax.plot(mid, i, "o", color=BLUE, ms=8)
        ax.annotate(f"{mid:+.1f}", (mid, i), xytext=(0, 8), textcoords="offset points", ha="center")
    ax.axvline(0, color="#c3c2b7", lw=1)
axes[1].axvline(5, color=GREY, lw=1, ls="--")
axes[1].text(5.3, -0.45, "limit +5%", color=MUTED, fontsize=9)
axes[0].set_yticks(range(4), [NAMES[k] for k in keys])
axes[0].set_ylim(-0.6, 3.6)
axes[0].set_title("Change in checkout conversion")
axes[0].set_xlabel("percentage points, 95% CI")
axes[1].set_title("Change in checkout latency")
axes[1].set_xlabel("% of control, 95% CI")
fig.tight_layout()
fig.savefig(FIG / "platform_effects.png")

# %% [markdown]
# **Does the lift fade?** Lift by enrolment week, as a check for a novelty effect.

# %%
df["enrol_week"] = (
    pd.to_datetime(df["first_exposure_date"]) - pd.Timestamp("2026-04-06")
).dt.days // 7
weekly = []
for w, g in df.groupby("enrol_week"):
    e = readout(g)["conversion"]
    weekly.append({"week": int(w) + 1, **{k: e[k] for k in ("diff", "ci_low", "ci_high")}})
results["lift_by_enrolment_week"] = weekly
pd.DataFrame(weekly).round(4)

# %% [markdown]
# ## 6. Loyalty perk: difference-in-differences
#
# The perk launched on 1 June in all nine Northeast states at once, so there is no random control
# group. The model compares the change in order rate there with the change in the other 18 states.

# %%
panel = con.execute("select * from marts.mart_loyalty_state_week order by state, week_start").df()
panel["orders"] = panel["orders"].astype(float)
panel["did"] = (panel["is_treated_region"] * panel["is_post"]).astype(float)
did = st.did_poisson(panel)
did["permutation_p"] = st.permutation_p_value(panel, n_perm=int(os.getenv("N_PERM", "500")))

# Pre-trend: were the Northeast states already drifting before launch?
pre = panel[panel["is_post"] == 0].copy()
weeks = (pre["week_start"] - pre["week_start"].max()).dt.days / 7
trend = st.did_poisson(pre.assign(did=pre["is_treated_region"] * weeks))
did["pretrend_per_week"], did["pretrend_p"] = trend["relative_lift"], trend["p_value"]

# Placebo: pretend the perk launched on 23 March, using pre-launch data only.
fake_post = (pre["week_start"] >= pd.Timestamp("2026-03-23")).astype(float)
placebo = st.did_poisson(pre.assign(did=pre["is_treated_region"] * fake_post))
did["placebo_lift"], did["placebo_p"] = placebo["relative_lift"], placebo["p_value"]

# Naive before/after in the Northeast, to show what skipping the control group would say.
ne = panel[panel["is_treated_region"] == 1].groupby("is_post")[["orders", "registered_users"]].sum()
ne_rate = ne["orders"] / ne["registered_users"]
did["naive_before_after"] = float(ne_rate[1] / ne_rate[0] - 1)
results["loyalty_did"] = did
pd.Series(did)

# %%
es = st.event_study(panel)
results["event_study"] = es[["week_from_launch", "coef", "ci_low", "ci_high"]].to_dict("records")
fig, ax = plt.subplots(figsize=(8, 3.2))
x = es["week_from_launch"]
pct = 100 * np.expm1(es[["coef", "ci_low", "ci_high"]])
ax.vlines(x, pct["ci_low"], pct["ci_high"], color=BLUE, lw=2)
ax.plot(x, pct["coef"], "o", color=BLUE, ms=8)
ax.axhline(0, color="#c3c2b7", lw=1)
ax.axvline(-1.5, color=GREY, lw=1, ls="--")
ax.text(-1.2, ax.get_ylim()[1] * 0.92, "perk launches", color=MUTED, fontsize=9)
ax.set_title("Northeast order rate relative to other states")
ax.set_xlabel("weeks from launch (three-week bins, last bin before launch = 0)")
ax.set_ylabel("% difference, 95% CI")
fig.tight_layout()
fig.savefig(FIG / "loyalty_event_study.png")

# %% [markdown]
# ## 7. Did the methods recover the built-in effects?
#
# Real experiments never get this check. Because behaviour here is simulated, the true effects are
# known.

# %%
truth = json.loads((ROOT / "data" / "ground_truth.json").read_text())
conv = results["converted_7d"]["raw"]
recovery = pd.DataFrame(
    {
        "true": [truth["experiment_absolute_lift"], truth["loyalty_order_rate_relative_lift"]],
        "estimate": [conv["diff"], did["relative_lift"]],
        "ci_low": [conv["ci_low"], did["ci_low"]],
        "ci_high": [conv["ci_high"], did["ci_high"]],
    },
    index=["checkout: conversion lift (points/100)", "loyalty: order rate lift"],
)
recovery["covered"] = recovery["true"].between(recovery["ci_low"], recovery["ci_high"])
results["ground_truth"] = truth
out = Path(os.getenv("RESULTS_PATH", ROOT / "docs" / "results.json"))
out.write_text(json.dumps(results, indent=2) + "\n")
recovery.round(4)
