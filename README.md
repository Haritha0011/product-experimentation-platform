# E-Commerce Checkout & Growth Analytics Platform

[![CI](https://github.com/Haritha0011/product-experimentation-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/Haritha0011/product-experimentation-platform/actions/workflows/ci.yml)

An end-to-end analytics build for a subscription e-commerce app: 10.3 million raw rows, Spark
sessionization, a tested dbt warehouse, an Airflow DAG, an A/B test with CUPED and guardrails, and a
difference-in-differences study.

> **About the data.** State mix, basket values, payment mix, freight and time of day are fitted to
> 98,666 real orders from [Olist's public dataset](https://github.com/olist/work-at-olist-data).
> User behaviour, the experiment and the loyalty perk are simulated, so the results below describe a
> simulated product. The effects built into the simulation are in `config/simulation.json`.

## Memo: should we ship the new checkout globally?

**No. Ship it on web, keep iOS at 50%, and hold Android until its checkout is faster.**

39,830 users who reached checkout were split 50/50 between 6 April and 10 May 2026.

| | Control | New checkout | Change (95% CI) | |
|---|---|---|---|---|
| Ordered within 7 days | 67.3% | 68.6% | **+1.3 pts** (+0.4 to +2.2), p = 0.004 | Improved |
| Subscribed within 7 days | 4.9% | 5.4% | +0.5 pts (+0.0 to +0.9) | Improved |
| Net revenue per user, 7 days (CUPED) | R$95.42 | R$99.46 | +R$4.03 (+0.89 to +7.17) | Improved |
| Checkout latency | 884 ms | 966 ms | **+9.3%** (+8.6% to +10.0%), limit +5% | **Fails** |
| Refunded share of orders | 3.6% | 3.3% | -0.3 pts (-0.7 to +0.1), limit +0.5 | Passes |
| Users opening a ticket | 5.4% | 5.0% | -0.4 pts (-0.8 to +0.0), limit +0.5 | Passes |
| Back on days 31 to 60 | 70.9% | 71.2% | +0.3 pts (-0.6 to +1.2), limit -1.0 | Passes |

**Why not everywhere.** The average hides a split between platforms.

![Conversion and latency change by platform](docs/figures/platform_effects.png)

- **Android** checkout got 18% slower and conversion did not move (-0.3 pts, -1.8 to +1.3).
- **Everywhere else** conversion rose 2.2 pts (+1.1 to +3.3) and latency stayed inside the limit.
- **iOS** alone is not settled: latency could be up to 5.5% worse, just over the limit.

**Trade-offs.** Holding Android delays the launch for 35% of checkout users, but the test shows no gain
there to lose. Shipping web now accepts some uncertainty on mobile web, where the lift is positive
but not significant by itself (+1.0 pts, -0.9 to +2.9).

**Next steps.** Fix Android latency and rerun the test there with about 19,000 users per arm. Keep iOS
at 50% until the latency interval clears 5%. Keep a 5% holdout on web to track retention.

**What could change this.** The Android comparison (p = 0.012 for the difference in lift) grouped
the other platforms together after seeing the latency failure, so the rerun should confirm it.

## Loyalty perk: did it work?

Yes. Orders per registered user rose about **9.0%** (95% CI 5.7% to 12.3%) in the nine Northeast states
where the perk launched, relative to the other 18. A plain before-and-after comparison would have
shown a 30% *drop*, because order rates per registered user were falling everywhere as older
accounts went quiet.

- Pre-launch trends do not differ detectably (p = 0.18), and a fake launch date finds nothing (p = 0.63).
- The Northeast ran slightly low for part of the pre-period, so the event study suggests the true
  effect may sit in the lower half of that range.

![Event study](docs/figures/loyalty_event_study.png)

## Power BI report

Two pages, built from [`bi/powerbi/product_experimentation.xlsx`](bi/powerbi/product_experimentation.xlsx).
The `.pbix` itself is not in the repo; [`bi/POWER_BI.md`](bi/POWER_BI.md) has the steps to rebuild it.

**Experiment readout.** Headline conversion, lift and p-value, the guardrail table, and lift and latency
change by platform. The memo above has the confidence intervals.

![Power BI experiment page with headline cards, guardrail table, and lift and latency bars by platform](docs/figures/power_bi_experiment.png)

**Funnel, growth and retention.** Sessions reaching each step from visit to subscribe, monthly active users, and
weekly retention by signup month. Active users climb in January because the 28-day window is still filling.

![Power BI page with the session funnel, monthly active users and retention curves](docs/figures/power_bi_funnel_growth_retention.png)

## How it fits together

```mermaid
flowchart LR
    G[Simulator<br/>fitted to Olist] --> S3[(S3 raw)]
    S3 --> SP[PySpark + Delta<br/>30-min sessions]
    SP --> W[(Snowflake<br/>or DuckDB)]
    S3 --> W
    W --> D[dbt<br/>staging, intermediate, marts]
    D --> N[Stats readout]
    D --> B[Dashboard]
    N --> B
    A[Airflow] -.runs daily.-> SP & W & D & N
```

| Layer | Where | Notes |
|---|---|---|
| Ingestion | `ingestion/` | 9.6M events plus orders, refunds, tickets and subscriptions, with duplicates, late events and bots |
| Sessionization | `spark/` | `sessionize.py` holds the logic; `databricks_sessionize.py` is the Databricks notebook that calls it |
| Warehouse | `dbt/`, `warehouse/` | 24 models, 65 data tests and a unit test; 3 incremental models that absorb late data |
| Orchestration | `airflow/` | Daily DAG with a local mode and a cloud mode |
| Statistics | `analytics/` | `stats.py`, the [executed notebook](analytics/experiment_readout.ipynb) and the [test design](docs/experiment_design.md) |
| BI | `bi/` | Dashboard extracts, a Power BI source workbook and its [build guide](bi/POWER_BI.md) |
| CI | `.github/workflows/ci.yml` | Lint, unit tests, a 20,000-user build with all dbt tests, and a DAG import check |

Details worth a look:

- **Rolling 7 and 28-day actives without a self-join.** `int_rolling_active_users` uses `LEAD` to turn
  active days into spans, then sums +1/-1 changes.
- **Incremental Spark that matches a full rebuild**, including sessions that cross midnight and events
  that land two days late (`tests/test_sessionize.py`).
- **Sample ratio mismatch as a dbt test**, so a broken split stops the pipeline before anyone reads a
  result.
- **CUPED, reported honestly.** It cut variance by 7.5% for revenue but only 1.2% for conversion. Everyone
  in the test had already reached checkout, and past orders say little about whether one checkout
  completes.
- **Checked against the known truth.** The built-in effects were +1.41 pts on conversion and +8.3% on
  orders; both confidence intervals contain them. An A/A simulation gives 4.7% false positives at
  the 5% level.

## Run it

Needs Python 3.12 and Java 17 or 21. The full build takes about four minutes on four cores.

```bash
git clone https://github.com/Haritha0011/product-experimentation-platform && cd product-experimentation-platform
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
make all              # or: make all USERS=20000 for a quick run
make test lint
```

With Airflow in Docker (open http://localhost:8080; the password is in the logs):

```bash
make data             # the DAG expects raw files to have landed
docker compose -f airflow/docker-compose.yml up --build
airflow dags test product_experimentation_daily 2026-08-02   # inside the container
```

For S3, Databricks and Snowflake, follow [docs/cloud_setup.md](docs/cloud_setup.md).

## Limits

- The cloud path has not run against real accounts yet. The dbt project builds and passes its tests on a local
  Snowflake emulator, and the S3 upload is tested against a mock. The Databricks notebook has not been run.
- Nine treated states out of 27 is a small number of clusters. The DiD uses state-clustered errors, and
  a permutation test agrees (p = 0.002).
- Real launches have confounders this simulation leaves out, such as the June festivals in the Northeast.
