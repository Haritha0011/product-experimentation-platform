-- Exact rolling 1/7/28-day distinct active users without a range self-join.
-- Each active day "covers" the next N days, cut short by the user's next active day, so a user is
-- counted once per day. Summing +1 at each cover start and -1 at each end gives the active count.
with next_activity as (
    select
        activity_date,
        lead(activity_date) over (partition by user_id order by activity_date) as next_activity_date
    from {{ ref('int_user_daily_activity') }}
),

windows as (
    select 1 as window_days
    union all
    select 7 as window_days
    union all
    select 28 as window_days
),

spans as (
    select
        windows.window_days,
        next_activity.activity_date as covered_from,
        least(
            cast({{ dbt.dateadd('day', 'windows.window_days', 'next_activity.activity_date') }} as date),
            coalesce(next_activity.next_activity_date, cast('9999-12-31' as date))
        ) as covered_until
    from next_activity
    cross join windows
),

deltas as (
    select
        window_days,
        covered_from as date_day,
        1 as delta
    from spans
    union all
    select
        window_days,
        covered_until as date_day,
        -1 as delta
    from spans
),

daily as (
    select
        window_days,
        date_day,
        sum(delta) as net_change
    from deltas
    group by window_days, date_day
),

days as (
    select date_day
    from {{ ref('dim_date') }}
    where
        date_day between
        (select min(activity_date) from {{ ref('int_user_daily_activity') }})
        and (select max(activity_date) from {{ ref('int_user_daily_activity') }})
),

running as (
    select
        windows.window_days,
        days.date_day,
        sum(coalesce(daily.net_change, 0)) over (
            partition by windows.window_days order by days.date_day
            rows between unbounded preceding and current row
        ) as active_users
    from days
    cross join windows
    left join daily
        on days.date_day = daily.date_day and windows.window_days = daily.window_days
)

select
    date_day,
    max(case when window_days = 1 then active_users end) as dau,
    max(case when window_days = 7 then active_users end) as wau,
    max(case when window_days = 28 then active_users end) as mau
from running
group by date_day
