{{ config(cluster_by=['session_date']) }}

select
    session_date,
    device,
    count(*) as visits,
    sum(reached_cart) as carts,
    sum(reached_checkout) as checkouts,
    sum(reached_order) as orders,
    sum(reached_subscribe) as subscribes,
    avg(checkout_to_order_seconds) as avg_checkout_to_order_seconds
from {{ ref('int_session_funnel') }}
group by session_date, device
