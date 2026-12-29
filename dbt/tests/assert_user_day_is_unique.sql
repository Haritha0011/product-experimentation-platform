select
    user_id,
    activity_date
from {{ ref('int_user_daily_activity') }}
group by user_id, activity_date
having count(*) > 1
