export DUCKDB_PATH ?= $(CURDIR)/data/warehouse.duckdb
export DBT_PROFILES_DIR ?= $(CURDIR)/dbt
USERS ?= 220000

.PHONY: all data sessions load dbt readout test lint
all: data sessions load dbt readout

data:
	python ingestion/generate_raw.py --users $(USERS)
sessions:
	python spark/sessionize.py
load:
	python warehouse/load_duckdb.py
dbt:
	cd dbt && dbt source freshness && dbt build --full-refresh
readout:
	bash analytics/run_readout.sh
	python bi/export_dashboard_data.py
	python bi/export_powerbi_workbook.py
test:
	pytest -q
lint:
	ruff check . && ruff format --check .
	sqlfluff lint dbt/models dbt/tests
