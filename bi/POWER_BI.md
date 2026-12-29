# Power BI build guide

Three pages, about an hour. Connect to Snowflake (`PRODUCT_ANALYTICS.MARTS`, role `REPORTER`, Import mode).
Without Snowflake, load the CSVs in `bi/data/` for the page visuals.

## Model

| From | To | Key |
|---|---|---|
| `fct_orders` | `dim_users` | `user_id` |
| `fct_orders` | `dim_date` | `order_date` = `date_day` |
| `fct_subscriptions` | `dim_users` | `user_id` |
| `fct_experiment_exposures` | `dim_users` | `user_id` |
| `mart_funnel_daily` | `dim_date` | `session_date` = `date_day` |
| `mart_growth_daily` | `dim_date` | `date_day` |

All are many-to-one with single-direction filters. Mark `dim_date` as the date table.

## Measures

```dax
Net Revenue = SUM ( fct_orders[net_revenue] )
Checkout Rate = DIVIDE ( SUM ( mart_funnel_daily[checkouts] ), SUM ( mart_funnel_daily[visits] ) )
Order Rate = DIVIDE ( SUM ( mart_funnel_daily[orders] ), SUM ( mart_funnel_daily[checkouts] ) )
Avg Stickiness = AVERAGE ( mart_growth_daily[stickiness] )

Users C = CALCULATE ( COUNTROWS ( fct_experiment_exposures ), fct_experiment_exposures[variant] = "control" )
Users T = CALCULATE ( COUNTROWS ( fct_experiment_exposures ), fct_experiment_exposures[variant] = "treatment" )
Conv C = CALCULATE ( AVERAGE ( fct_experiment_exposures[converted_7d] ), fct_experiment_exposures[variant] = "control" )
Conv T = CALCULATE ( AVERAGE ( fct_experiment_exposures[converted_7d] ), fct_experiment_exposures[variant] = "treatment" )
Lift = [Conv T] - [Conv C]
Lift SE = SQRT ( DIVIDE ( [Conv C] * ( 1 - [Conv C] ), [Users C] ) + DIVIDE ( [Conv T] * ( 1 - [Conv T] ), [Users T] ) )
Lift Low = [Lift] - 1.96 * [Lift SE]
Lift High = [Lift] + 1.96 * [Lift SE]
Lift p-value = 2 * ( 1 - NORM.S.DIST ( ABS ( DIVIDE ( [Lift], [Lift SE] ) ), TRUE ) )

SRM p-value =
VAR n = [Users C] + [Users T]
VAR chi2 = DIVIDE ( ( [Users T] - [Users C] ) ^ 2, n )
RETURN CHISQ.DIST.RT ( chi2, 1 )

Latency Change =
VAR c = CALCULATE ( AVERAGE ( fct_experiment_exposures[checkout_latency_ms] ), fct_experiment_exposures[variant] = "control" )
VAR t = CALCULATE ( AVERAGE ( fct_experiment_exposures[checkout_latency_ms] ), fct_experiment_exposures[variant] = "treatment" )
RETURN DIVIDE ( t - c, c )
```

## Pages

1. **Experiment readout.** Cards for `Lift`, its interval, `Lift p-value` and `SRM p-value`. A bar chart of
   `Lift` by `device` with error bars from `Lift Low` and `Lift High`. A bar chart of `Latency Change` by
   `device` with a constant line at 5%.
2. **Funnel and growth.** Funnel visual from `mart_funnel_daily`, line charts of `mau` and `Net Revenue`, slicers
   for `device` and month.
3. **Retention.** Line chart of `mart_cohort_retention[retention_rate]` by `week_number`, one line per
   `cohort_month`. Matrix of `churn_rate` by month and tier from `mart_subscription_monthly`.

Check against `docs/results.json`: with no filters, `Lift` is 0.0133 and `Lift p-value` is 0.004.
