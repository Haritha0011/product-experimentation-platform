-- Already deduplicated, bot-filtered and sessionized by spark/sessionize.py.
select
    event_id,
    session_id,
    user_id,
    event_ts,
    session_date,
    event_type,
    device,
    latency_ms
from {{ source('raw', 'events') }}
