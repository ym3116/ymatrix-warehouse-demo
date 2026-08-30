PYTHON ?= python3
VENV_PYTHON := .venv/bin/python
REQUIREMENTS_STAMP := .venv/.requirements-installed
DB_PATH := data/ecommerce_demo.db
REPORT_PATH := results/dashboard.html
WEB_PORT ?= 8000

.DEFAULT_GOAL := help

.PHONY: help setup generate doctor init sync verify warehouse warehouse-verify report web demo

help:
	@printf '%s\n' \
		'make setup     Create .venv and install project dependencies' \
		'make generate  Rebuild the SQLite business database' \
		'make doctor    Check configuration, source, connection, and permissions' \
		'make init      Create the empty YMatrix ODS schema and tables' \
		'make sync      Recreate ODS table contents from SQLite atomically' \
		'make verify    Compare source and target counts, keys, and relationships' \
		'make warehouse Build the DWD, DWS, and ADS warehouse layers' \
		'make warehouse-verify  Validate warehouse layers and business metrics' \
		'make report    Generate the offline HTML business dashboard' \
		'make web       Serve the dashboard at http://localhost:$(WEB_PORT)' \
		'make demo      Run the complete SQLite-to-dashboard workflow'

setup: $(REQUIREMENTS_STAMP)

generate: setup
	$(VENV_PYTHON) data_generator/generate_data.py \
		--database "$(DB_PATH)" \
		--schema sql/sqlite/01_schema.sql \
		--seed-data sql/sqlite/02_seed.sql \
		--seed 42 \
		--users 300 \
		--products 100 \
		--orders 2000 \
		--days 60 \
		--start-date 2026-06-01

doctor: setup
	$(VENV_PYTHON) -m data_sync.sync_to_ymatrix --mode doctor

init: doctor
	$(VENV_PYTHON) -m data_sync.sync_to_ymatrix --mode init

sync: doctor
	$(VENV_PYTHON) -m data_sync.sync_to_ymatrix --mode sync

verify: setup
	$(VENV_PYTHON) -m data_sync.verify_sync

warehouse: doctor
	$(VENV_PYTHON) -m warehouse.build_warehouse

warehouse-verify: setup
	$(VENV_PYTHON) -m warehouse.verify_warehouse

report: setup
	$(VENV_PYTHON) -m reporting.generate_dashboard --output "$(REPORT_PATH)"

web: setup
	@if [ ! -f "$(REPORT_PATH)" ]; then \
		printf '%s\n' 'Dashboard not found. Run make report first.'; \
		exit 1; \
	fi
	@printf '%s\n' \
		'Serving dashboard at http://localhost:$(WEB_PORT)' \
		'Press Ctrl-C to stop.'
	@cd results && "$(CURDIR)/$(VENV_PYTHON)" -m http.server \
		--bind 127.0.0.1 "$(WEB_PORT)"

demo:
	@$(MAKE) --no-print-directory generate
	@$(MAKE) --no-print-directory sync
	@$(MAKE) --no-print-directory verify
	@$(MAKE) --no-print-directory warehouse
	@$(MAKE) --no-print-directory warehouse-verify
	@$(MAKE) --no-print-directory report

$(VENV_PYTHON):
	$(PYTHON) -m venv .venv

$(REQUIREMENTS_STAMP): requirements.txt $(VENV_PYTHON)
	$(VENV_PYTHON) -m pip install --disable-pip-version-check -r requirements.txt
	@touch "$(REQUIREMENTS_STAMP)"
