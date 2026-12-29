-- The analysis unit: each user's first exposure. Users first exposed after enrolment closed are
-- left out because they would not have a full 7-day conversion window.
with ranked as (
    select
        *,
        row_number() over (
            partition by experiment_name, user_id
            order by exposure_ts, exposure_id
        ) as exposure_rank,
        count(*) over (partition by experiment_name, user_id) as exposure_count
    from {{ ref('stg_experiment_exposures') }}
)

select
    experiment_name,
    user_id,
    variant,
    exposure_ts as first_exposure_ts,
    device,
    exposure_count
from ranked
where
    exposure_rank = 1
    and cast(exposure_ts as date) between
    cast('{{ var("experiment_start") }}' as date) and cast('{{ var("experiment_enrol_end") }}' as date)
