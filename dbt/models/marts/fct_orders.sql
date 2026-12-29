{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='order_id',
    cluster_by=['order_date']
) }}

with refunds as (
    select
        order_id,
        sum(refund_amount) as refund_amount,
        min(refund_ts) as first_refund_ts,
        max(refund_ts) as last_refund_ts
    from {{ ref('stg_refunds') }}
    group by order_id
),

orders as (
    select
        orders.order_id,
        orders.user_id,
        orders.order_ts,
        orders.order_date,
        orders.device,
        orders.payment_type,
        orders.order_status,
        orders.item_amount,
        orders.discount_amount,
        orders.freight_amount,
        refunds.first_refund_ts,
        orders.item_amount - orders.discount_amount as gross_revenue,
        coalesce(refunds.refund_amount, 0) as refund_amount,
        case
            when orders.order_status = 'cancelled' then 0
            else orders.item_amount - orders.discount_amount - coalesce(refunds.refund_amount, 0)
        end as net_revenue,
        greatest(orders.order_ts, coalesce(refunds.last_refund_ts, orders.order_ts)) as updated_at,
        row_number() over (
            partition by orders.user_id
            order by orders.order_ts, orders.order_id
        ) as user_order_number,
        {{ dbt.datediff(
            'lag(orders.order_ts) over (partition by orders.user_id order by orders.order_ts, orders.order_id)',
            'orders.order_ts',
            'day'
        ) }} as days_since_previous_order
    from {{ ref('stg_orders') }} as orders
    left join refunds on orders.order_id = refunds.order_id
)

select * from orders
{% if is_incremental() %}
    -- updated_at moves when a refund lands, so old orders are picked up again.
    where updated_at >= (
        select {{ dbt.dateadd('day', -var('incremental_lookback_days'), 'max(updated_at)') }} from {{ this }}
    )
{% endif %}
