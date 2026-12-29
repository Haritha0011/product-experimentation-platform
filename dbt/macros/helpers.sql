{# Use the plain layer name (staging, marts...) instead of dbt's <target>_<layer> default. #}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name | trim if custom_schema_name else target.schema }}
{%- endmacro %}

{# One row per calendar day between two date expressions, inclusive. #}
{% macro date_spine(start_date, end_date) -%}
    {{ return(adapter.dispatch('date_spine')(start_date, end_date)) }}
{%- endmacro %}

{% macro default__date_spine(start_date, end_date) -%}
    select cast(unnest(generate_series(
        cast('{{ start_date }}' as timestamp), cast('{{ end_date }}' as timestamp), interval 1 day
    )) as date) as date_day
{%- endmacro %}

{% macro snowflake__date_spine(start_date, end_date) -%}
    select dateadd(day, row_number() over (order by null) - 1, cast('{{ start_date }}' as date)) as date_day
    from table(generator(rowcount => 5000))
    qualify date_day <= cast('{{ end_date }}' as date)
{%- endmacro %}

{# Filter for incremental models that replace whole days. target_column is the name in this model. #}
{% macro incremental_days(source_column, target_column=none) -%}
    {%- set target_column = target_column or source_column -%}
    {% if is_incremental() -%}
        where {{ source_column }} >= (
            select {{ dbt.dateadd('day', -var('incremental_lookback_days'), 'max(' ~ target_column ~ ')') }}
            from {{ this }}
        )
    {%- endif %}
{%- endmacro %}
