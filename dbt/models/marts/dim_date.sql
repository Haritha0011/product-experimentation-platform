with days as (
    {{ date_spine('2025-01-01', '2026-12-31') }}
)

select
    date_day,
    cast({{ dbt.date_trunc('week', 'date_day') }} as date) as week_start,
    cast({{ dbt.date_trunc('month', 'date_day') }} as date) as month_start,
    extract(year from date_day) as calendar_year,
    extract(month from date_day) as calendar_month,
    extract(dow from date_day) as day_of_week,
    extract(dow from date_day) in (0, 6) as is_weekend
from days
