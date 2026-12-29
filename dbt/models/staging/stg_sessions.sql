select
    session_id,
    user_id,
    session_date,
    session_start_ts,
    session_end_ts,
    device,
    event_count,
    product_views,
    {{ dbt.datediff('session_start_ts', 'session_end_ts', 'second') }} as duration_seconds
from {{ source('raw', 'sessions') }}
