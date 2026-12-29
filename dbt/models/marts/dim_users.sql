{{ config(cluster_by=['signup_date']) }}

with order_stats as (
    select
        user_id,
        min(order_ts) as first_order_ts,
        max(order_ts) as last_order_ts,
        count(*) as lifetime_orders,
        sum(net_revenue) as lifetime_order_revenue
    from {{ ref('fct_orders') }}
    where order_status = 'completed'
    group by user_id
),

subscription_stats as (
    select
        user_id,
        min(started_ts) as first_subscribed_ts,
        sum(subscription_revenue) as lifetime_subscription_revenue,
        max(case when cancelled_ts is null then tier end) as current_tier
    from {{ ref('fct_subscriptions') }}
    group by user_id
)

select
    users.user_id,
    users.signup_ts,
    users.signup_date,
    users.state,
    regions.region,
    users.acquisition_channel,
    users.primary_device,
    features.last_session_date,
    features.active_days_28d,
    order_stats.first_order_ts,
    order_stats.last_order_ts,
    subscription_stats.first_subscribed_ts,
    subscription_stats.current_tier,
    case
        when subscription_stats.current_tier is not null then 'subscriber'
        when subscription_stats.first_subscribed_ts is not null then 'churned_subscriber'
        when order_stats.lifetime_orders > 0 then 'buyer'
        else 'non_buyer'
    end as lifecycle_stage,
    coalesce(order_stats.lifetime_orders, 0) as lifetime_orders,
    coalesce(order_stats.lifetime_order_revenue, 0) as lifetime_order_revenue,
    coalesce(subscription_stats.lifetime_subscription_revenue, 0) as lifetime_subscription_revenue,
    coalesce(order_stats.lifetime_order_revenue, 0)
    + coalesce(subscription_stats.lifetime_subscription_revenue, 0) as lifetime_revenue
from {{ ref('stg_users') }} as users
left join {{ ref('state_regions') }} as regions on users.state = regions.state
left join {{ ref('stg_user_features') }} as features on users.user_id = features.user_id
left join order_stats on users.user_id = order_stats.user_id
left join subscription_stats on users.user_id = subscription_stats.user_id
