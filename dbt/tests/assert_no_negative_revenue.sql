-- Refunds can never exceed what the customer paid.
select *
from {{ ref('fct_orders') }}
where net_revenue < 0 or gross_revenue < 0 or refund_amount < 0
