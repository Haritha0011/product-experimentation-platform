select
    exposure_id,
    experiment_name,
    user_id,
    variant,
    cast(exposure_ts as timestamp) as exposure_ts,
    device
from {{ source('raw', 'experiment_exposures') }}
qualify row_number() over (partition by exposure_id order by _loaded_at desc) = 1
