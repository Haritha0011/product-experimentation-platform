-- Weekly retention by signup month. A user only counts towards week N once week N has fully
-- elapsed for them, so recent cohorts do not look artificially bad.
with bounds as (
    select
        min(activity_date) as first_date,
        max(activity_date) as last_date
    from {{ ref('int_user_daily_activity') }}
),

cohort_users as (
    select
        users.user_id,
        users.signup_date,
        bounds.last_date,
        cast({{ dbt.date_trunc('month', 'users.signup_date') }} as date) as cohort_month
    from {{ ref('stg_users') }} as users
    cross join bounds
    where users.signup_date >= bounds.first_date
),

week_numbers as (
    select distinct cast(floor({{ dbt.datediff('bounds.first_date', 'dim_date.date_day', 'day') }} / 7) as integer) as week_number
    from {{ ref('dim_date') }} as dim_date
    cross join bounds
    where dim_date.date_day between bounds.first_date and {{ dbt.dateadd('day', 90, 'bounds.first_date') }}
),

eligible as (
    select
        cohort_users.cohort_month,
        week_numbers.week_number,
        count(*) as eligible_users
    from cohort_users
    cross join week_numbers
    where
        {{ dbt.datediff('cohort_users.signup_date', 'cohort_users.last_date', 'day') }}
        >= week_numbers.week_number * 7 + 6
    group by cohort_users.cohort_month, week_numbers.week_number
),

retained as (
    select
        cohort_users.cohort_month,
        cast(floor({{ dbt.datediff('cohort_users.signup_date', 'daily.activity_date', 'day') }} / 7) as integer) as week_number,
        count(distinct cohort_users.user_id) as retained_users
    from cohort_users
    inner join {{ ref('int_user_daily_activity') }} as daily
        on cohort_users.user_id = daily.user_id and cohort_users.signup_date <= daily.activity_date
    where
        {{ dbt.datediff('cohort_users.signup_date', 'cohort_users.last_date', 'day') }}
        >= floor({{ dbt.datediff('cohort_users.signup_date', 'daily.activity_date', 'day') }} / 7) * 7 + 6
    group by 1, 2
)

select
    eligible.cohort_month,
    eligible.week_number,
    eligible.eligible_users,
    coalesce(retained.retained_users, 0) as retained_users,
    coalesce(retained.retained_users, 0) * 1.0 / eligible.eligible_users as retention_rate
from eligible
left join retained
    on
        eligible.cohort_month = retained.cohort_month
        and eligible.week_number = retained.week_number
