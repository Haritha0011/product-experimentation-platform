-- State-by-week panel for the difference-in-differences readout. The perk launched only in the
-- nine Northeast states, so those are the treated units.
with weeks as (
    select distinct week_start
    from {{ ref('dim_date') }}
    where
        week_start between
        (select min(activity_date) from {{ ref('int_user_daily_activity') }})
        -- Complete weeks only.
        and (select {{ dbt.dateadd('day', -6, 'max(activity_date)') }} from {{ ref('int_user_daily_activity') }})
),

registered as (
    select
        weeks.week_start,
        users.state,
        count(*) as registered_users
    from weeks
    inner join {{ ref('stg_users') }} as users on weeks.week_start > users.signup_date
    group by weeks.week_start, users.state
),

weekly_orders as (
    select
        users.state,
        cast({{ dbt.date_trunc('week', 'orders.order_date') }} as date) as week_start,
        count(*) as orders,
        sum(orders.net_revenue) as net_revenue
    from {{ ref('fct_orders') }} as orders
    inner join {{ ref('stg_users') }} as users on orders.user_id = users.user_id
    where orders.order_status = 'completed'
    group by 1, 2
)

select
    registered.state,
    regions.region,
    registered.week_start,
    registered.registered_users,
    coalesce(weekly_orders.orders, 0) as orders,
    coalesce(weekly_orders.net_revenue, 0) as net_revenue,
    case when regions.region = 'Northeast' then 1 else 0 end as is_treated_region,
    case when registered.week_start >= cast('{{ var("loyalty_launch") }}' as date) then 1 else 0 end as is_post
from registered
inner join {{ ref('state_regions') }} as regions on registered.state = regions.state
left join weekly_orders
    on registered.state = weekly_orders.state and registered.week_start = weekly_orders.week_start
