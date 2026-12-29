-- Chi-square on a planned 50/50 split; 10.83 is the critical value for p = 0.001 at 1 df.
with arms as (
    select
        sum(case when variant = 'treatment' then 1 else 0 end) as treatment_users,
        count(*) as total_users
    from {{ ref('fct_experiment_exposures') }}
)

select *
from arms
where power(2 * treatment_users - total_users, 2) * 1.0 / total_users > 10.83
