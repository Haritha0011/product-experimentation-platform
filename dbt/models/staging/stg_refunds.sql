select
    refund_id,
    order_id,
    cast(refund_ts as timestamp) as refund_ts,
    cast(refund_amount as decimal(12, 2)) as refund_amount
from {{ source('raw', 'refunds') }}
qualify row_number() over (partition by refund_id order by _loaded_at desc) = 1
