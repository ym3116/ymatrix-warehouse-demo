PYTHON ?= python3
VENV_PYTHON := .venv/bin/python
DB_PATH := data/ecommerce_demo.db

.PHONY: generate

generate: $(VENV_PYTHON)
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

$(VENV_PYTHON):
	$(PYTHON) -m venv .venv

