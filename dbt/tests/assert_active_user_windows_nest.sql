select *
from {{ ref('mart_growth_daily') }}
where dau > wau or wau > mau
