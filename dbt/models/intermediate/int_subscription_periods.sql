-- Collapses started / renewed / cancelled events into one row per subscription.
with collapsed as (
    select
        subscription_id,
        user_id,
        max(tier) as tier,
        max(monthly_price) as monthly_price,
        min(case when event_type = 'started' then event_ts end) as started_ts,
        max(case when event_type = 'cancelled' then event_ts end) as cancelled_ts,
        sum(case when event_type in ('started', 'renewed') then 1 else 0 end) as paid_periods
    from {{ ref('stg_subscription_events') }}
    group by subscription_id, user_id
)

select
    subscription_id,
    user_id,
    tier,
    monthly_price,
    started_ts,
    cancelled_ts,
    paid_periods,
    paid_periods * monthly_price as subscription_revenue,
    row_number() over (partition by user_id order by started_ts) as subscription_number,
    lead(started_ts) over (partition by user_id order by started_ts) as next_started_ts
from collapsed
