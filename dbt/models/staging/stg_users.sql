select
    user_id,
    cast(signup_ts as timestamp) as signup_ts,
    cast(cast(signup_ts as timestamp) as date) as signup_date,
    upper(state) as state,
    acquisition_channel,
    primary_device
from {{ source('raw', 'users') }}
qualify row_number() over (partition by user_id order by _loaded_at desc) = 1
