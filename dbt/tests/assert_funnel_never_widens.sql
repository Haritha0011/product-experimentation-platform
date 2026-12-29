-- Each funnel step must be a subset of the one before it.
select *
from {{ ref('mart_funnel_daily') }}
where carts > visits or checkouts > carts or orders > checkouts or subscribes > orders
