with signups as (
    select
        signup_date,
        count(*) as new_users
    from {{ ref('stg_users') }}
    group by signup_date
),

orders as (
    select
        order_date,
        count(*) as orders,
        sum(net_revenue) as net_revenue
    from {{ ref('fct_orders') }}
    where order_status = 'completed'
    group by order_date
)

select
    active.date_day,
    active.dau,
    active.wau,
    active.mau,
    -- MAU is still filling up for the first 27 days of data, so stickiness is undefined there.
    case
        when row_number() over (order by active.date_day) >= 28
            then active.dau * 1.0 / nullif(active.mau, 0)
    end as stickiness,
    coalesce(signups.new_users, 0) as new_users,
    coalesce(orders.orders, 0) as orders,
    coalesce(orders.net_revenue, 0) as net_revenue,
    avg(orders.net_revenue) over (
        order by active.date_day
        rows between 6 preceding and current row
    ) as net_revenue_7d_avg
from {{ ref('int_rolling_active_users') }} as active
left join signups on active.date_day = signups.signup_date
left join orders on active.date_day = orders.order_date
