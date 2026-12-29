with months as (
    select distinct
        month_start,
        cast({{ dbt.dateadd('month', 1, 'month_start') }} as date) as next_month_start
    from {{ ref('dim_date') }}
    where
        month_start between
        (select cast({{ dbt.date_trunc('month', 'min(started_date)') }} as date) from {{ ref('fct_subscriptions') }})
        and (select cast({{ dbt.date_trunc('month', 'max(started_date)') }} as date) from {{ ref('fct_subscriptions') }})
)

select
    months.month_start,
    subs.tier,
    sum(case when subs.started_date < months.month_start then 1 else 0 end) as active_at_start,
    sum(case when subs.started_date >= months.month_start then 1 else 0 end) as started,
    sum(case when subs.cancelled_date < months.next_month_start then 1 else 0 end) as cancelled,
    sum(case
        when subs.started_date < months.month_start and subs.cancelled_date < months.next_month_start then 1
        else 0
    end) * 1.0
    / nullif(sum(case when subs.started_date < months.month_start then 1 else 0 end), 0) as churn_rate,
    sum(case
        when subs.cancelled_date is null or subs.cancelled_date >= months.next_month_start then subs.monthly_price
        else 0
    end) as ending_mrr
from months
inner join {{ ref('fct_subscriptions') }} as subs
    on
        months.next_month_start > subs.started_date
        and (subs.cancelled_date is null or months.month_start <= subs.cancelled_date)
group by months.month_start, subs.tier
