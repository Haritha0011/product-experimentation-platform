-- Every order row needs an order_complete event. Allow 0.1% for tracking loss.
with counts as (
    select
        (
            select count(*) from {{ ref('stg_events') }}
            where event_type = 'order_complete'
        ) as event_orders,
        (select count(*) from {{ ref('fct_orders') }}) as table_orders
)

select *
from counts
where abs(event_orders - table_orders) > 0.001 * table_orders
