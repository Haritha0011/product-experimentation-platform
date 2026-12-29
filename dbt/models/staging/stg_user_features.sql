select
    user_id,
    as_of_date,
    first_session_date,
    last_session_date,
    sessions_total,
    sessions_28d,
    active_days_28d,
    avg_session_minutes,
    days_since_last_session
from {{ source('raw', 'user_features') }}
