select
    ticket_id,
    user_id,
    cast(created_ts as timestamp) as created_ts,
    category
from {{ source('raw', 'support_tickets') }}
qualify row_number() over (partition by ticket_id order by _loaded_at desc) = 1
