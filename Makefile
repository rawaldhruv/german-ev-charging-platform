PYTHON ?= python3

.PHONY: install lint test compile check verify-data etl etl-postgres dashboard-data serve-dashboard postgres-up postgres-down

install:
	$(PYTHON) -m pip install -e . -r requirements-dev.txt

lint:
	$(PYTHON) -m ruff check src tests scripts

test:
	PYTHONPYCACHEPREFIX=.pycache PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

compile:
	PYTHONPYCACHEPREFIX=.pycache $(PYTHON) -m compileall -q src tests

check: lint compile test
	node --check dashboard/dashboard.js

verify-data:
	$(PYTHON) scripts/verify_exports.py --data-dir data --report data/reports/static_validation.json

etl:
	PYTHONPATH=src $(PYTHON) -m ev_charging run --source "$${SOURCE}" --output data

etl-postgres:
	PYTHONPATH=src $(PYTHON) -m ev_charging run --source "$${SOURCE}" --output data --postgres

dashboard-data:
	$(PYTHON) scripts/generate_dashboard_city_data.py

serve-dashboard:
	PYTHONPATH=src $(PYTHON) -m ev_charging serve-dashboard

postgres-up:
	docker compose up -d postgres

postgres-down:
	docker compose down
