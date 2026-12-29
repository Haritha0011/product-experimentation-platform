select
    subscription_id,
    user_id,
    cast(event_ts as timestamp) as event_ts,
    event_type,
    tier,
    cast(monthly_price as decimal(8, 2)) as monthly_price
from {{ source('raw', 'subscription_events') }}
