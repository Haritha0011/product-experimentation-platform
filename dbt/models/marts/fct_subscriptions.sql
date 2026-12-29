select
    subscription_id,
    user_id,
    tier,
    monthly_price,
    started_ts,
    cancelled_ts,
    paid_periods,
    subscription_revenue,
    subscription_number,
    cast(started_ts as date) as started_date,
    cast(cancelled_ts as date) as cancelled_date,
    cancelled_ts is null as is_active,
    subscription_number > 1 as is_resubscription,
    {{ dbt.datediff('cancelled_ts', 'next_started_ts', 'day') }} as days_to_winback
from {{ ref('int_subscription_periods') }}
