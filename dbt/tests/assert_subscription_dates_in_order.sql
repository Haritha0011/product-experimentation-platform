select *
from {{ ref('fct_subscriptions') }}
where cancelled_ts < started_ts
