{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='session_date',
    cluster_by=['session_date']
) }}

-- One row per session with the furthest funnel step it reached. Whole days are replaced on
-- incremental runs, because a late event can change where sessions start.
with session_steps as (
    select
        session_id,
        user_id,
        session_date,
        max(case event_type
            when 'add_to_cart' then 2
            when 'checkout_start' then 3
            when 'order_complete' then 4
            when 'subscribe' then 5
            else 1
        end) as furthest_step,
        min(case when event_type = 'checkout_start' then event_ts end) as first_checkout_ts,
        min(case when event_type = 'order_complete' then event_ts end) as first_order_ts
    from {{ ref('stg_events') }}
    {{ incremental_days('session_date') }}
    group by session_id, user_id, session_date
)

select
    session_steps.session_id,
    session_steps.user_id,
    session_steps.session_date,
    stg_sessions.device,
    stg_sessions.duration_seconds,
    session_steps.furthest_step,
    1 as reached_visit,
    case when session_steps.furthest_step >= 2 then 1 else 0 end as reached_cart,
    case when session_steps.furthest_step >= 3 then 1 else 0 end as reached_checkout,
    case when session_steps.furthest_step >= 4 then 1 else 0 end as reached_order,
    case when session_steps.furthest_step >= 5 then 1 else 0 end as reached_subscribe,
    {{ dbt.datediff('session_steps.first_checkout_ts', 'session_steps.first_order_ts', 'second') }}
        as checkout_to_order_seconds
from session_steps
inner join {{ ref('stg_sessions') }} as stg_sessions
    on session_steps.session_id = stg_sessions.session_id
