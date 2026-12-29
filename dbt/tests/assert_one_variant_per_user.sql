-- A user who saw both variants means the assignment service is broken.
select user_id
from {{ ref('stg_experiment_exposures') }}
group by experiment_name, user_id
having count(distinct variant) > 1
