{{ config(cluster_by=['experiment_name', 'variant']) }}

-- One row per enrolled user, with outcomes, guardrails and pre-exposure covariates for CUPED.
with exposed as (
    select * from {{ ref('int_experiment_first_exposure') }}
),

order_outcomes as (
    select
        exposed.user_id,
        sum(case
            when
                orders.order_ts >= exposed.first_exposure_ts
                and orders.order_ts < {{ dbt.dateadd('day', 7, 'exposed.first_exposure_ts') }}
                then 1
            else 0
        end) as orders_7d,
        sum(case
            when
                orders.order_ts >= exposed.first_exposure_ts
                and orders.order_ts < {{ dbt.dateadd('day', 7, 'exposed.first_exposure_ts') }}
                and orders.first_refund_ts < {{ dbt.dateadd('day', 30, 'orders.order_ts') }}
                then 1
            else 0
        end) as refunded_orders_7d,
        sum(case
            when
                orders.order_ts >= exposed.first_exposure_ts
                and orders.order_ts < {{ dbt.dateadd('day', 7, 'exposed.first_exposure_ts') }}
                then orders.net_revenue
            else 0
        end) as net_revenue_7d,
        sum(case when orders.order_ts < exposed.first_exposure_ts then 1 else 0 end) as pre_orders_56d,
        sum(case when orders.order_ts < exposed.first_exposure_ts then orders.gross_revenue else 0 end)
            as pre_revenue_56d
    from exposed
    inner join {{ ref('fct_orders') }} as orders
        on
            exposed.user_id = orders.user_id
            and orders.order_ts >= {{ dbt.dateadd('day', -56, 'exposed.first_exposure_ts') }}
            and orders.order_ts < {{ dbt.dateadd('day', 7, 'exposed.first_exposure_ts') }}
    group by exposed.user_id
),

activity as (
    select
        exposed.user_id,
        sum(case when daily.activity_date < cast(exposed.first_exposure_ts as date) then daily.sessions else 0 end)
            as pre_sessions_56d,
        max(case
            when
                daily.activity_date
                >= cast({{ dbt.dateadd('day', 31, 'exposed.first_exposure_ts') }} as date)
                then 1
            else 0
        end) as retained_d31_60
    from exposed
    inner join {{ ref('int_user_daily_activity') }} as daily
        on
            exposed.user_id = daily.user_id
            and daily.activity_date >= cast({{ dbt.dateadd('day', -56, 'exposed.first_exposure_ts') }} as date)
            and daily.activity_date <= cast({{ dbt.dateadd('day', 60, 'exposed.first_exposure_ts') }} as date)
    group by exposed.user_id
),

subscriptions as (
    select distinct exposed.user_id
    from exposed
    inner join {{ ref('fct_subscriptions') }} as subs
        on
            exposed.user_id = subs.user_id
            and subs.started_ts >= exposed.first_exposure_ts
            and subs.started_ts < {{ dbt.dateadd('day', 7, 'exposed.first_exposure_ts') }}
),

tickets as (
    select distinct exposed.user_id
    from exposed
    inner join {{ ref('stg_support_tickets') }} as tickets
        on
            exposed.user_id = tickets.user_id
            and tickets.created_ts >= exposed.first_exposure_ts
            and tickets.created_ts < {{ dbt.dateadd('day', 30, 'exposed.first_exposure_ts') }}
),

latency as (
    select
        exposed.user_id,
        avg(events.latency_ms) as checkout_latency_ms
    from exposed
    inner join {{ ref('stg_events') }} as events
        on
            exposed.user_id = events.user_id
            and events.event_ts >= exposed.first_exposure_ts
            and events.event_ts < {{ dbt.dateadd('day', 7, 'exposed.first_exposure_ts') }}
    where events.event_type in ('checkout_start', 'order_complete', 'subscribe')
    group by exposed.user_id
)

select
    exposed.experiment_name,
    exposed.user_id,
    exposed.variant,
    exposed.first_exposure_ts,
    cast(exposed.first_exposure_ts as date) as first_exposure_date,
    exposed.device,
    users.state,
    latency.checkout_latency_ms,
    case when order_outcomes.orders_7d > 0 then 1 else 0 end as converted_7d,
    case when subscriptions.user_id is not null then 1 else 0 end as subscribed_7d,
    case when tickets.user_id is not null then 1 else 0 end as ticket_30d,
    coalesce(activity.retained_d31_60, 0) as retained_d31_60,
    coalesce(order_outcomes.orders_7d, 0) as orders_7d,
    coalesce(order_outcomes.refunded_orders_7d, 0) as refunded_orders_7d,
    coalesce(order_outcomes.net_revenue_7d, 0) as net_revenue_7d,
    coalesce(order_outcomes.pre_orders_56d, 0) as pre_orders_56d,
    coalesce(order_outcomes.pre_revenue_56d, 0) as pre_revenue_56d,
    coalesce(activity.pre_sessions_56d, 0) as pre_sessions_56d
from exposed
inner join {{ ref('stg_users') }} as users on exposed.user_id = users.user_id
left join order_outcomes on exposed.user_id = order_outcomes.user_id
left join activity on exposed.user_id = activity.user_id
left join subscriptions on exposed.user_id = subscriptions.user_id
left join tickets on exposed.user_id = tickets.user_id
left join latency on exposed.user_id = latency.user_id
