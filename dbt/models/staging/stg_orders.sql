select
    order_id,
    user_id,
    cast(order_ts as timestamp) as order_ts,
    cast(cast(order_ts as timestamp) as date) as order_date,
    cast(item_amount as decimal(12, 2)) as item_amount,
    cast(discount_amount as decimal(12, 2)) as discount_amount,
    cast(freight_amount as decimal(12, 2)) as freight_amount,
    lower(payment_type) as payment_type,
    lower(order_status) as order_status,
    device
from {{ source('raw', 'orders') }}
qualify row_number() over (partition by order_id order by _loaded_at desc) = 1
