{{ config(
    materialized='incremental',
    incremental_strategy='delete+insert',
    unique_key='activity_date',
    cluster_by=['activity_date']
) }}

select
    user_id,
    session_date as activity_date,
    count(*) as sessions,
    sum(product_views) as product_views,
    sum(duration_seconds) as duration_seconds
from {{ ref('stg_sessions') }}
{{ incremental_days('session_date', 'activity_date') }}
group by user_id, session_date
