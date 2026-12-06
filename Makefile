PYTHON ?= python3
NODE ?= node
DEV_HOST ?= 127.0.0.1
DEV_PORT ?= 8097
DB_PATH ?= data/energia.sqlite
DEMO_DIR ?= data/demo

.DEFAULT_GOAL := help
.PHONY: help dev db-init demo test check

help:
	@printf '%s\n' 'make dev    Avvia lo scheletro di sviluppo su 127.0.0.1:8097' 'make db-init Inizializza o aggiorna SQLite' 'make demo   Genera PDF sintetici e archivio demo separato' 'make test   Esegue i test Python e le esclusioni Git' 'make check  Esegue i test e verifica la sintassi JavaScript'

dev:
	PYTHONPATH=src $(PYTHON) -m energia --host $(DEV_HOST) --port $(DEV_PORT)

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

check: test
	$(NODE) --check src/energia/ui/assets/tariffs.js
	$(NODE) --check src/energia/ui/assets/app.js
	$(NODE) --check src/energia/ui/assets/backups.js
	$(NODE) --check src/energia/ui/assets/history.js
	$(NODE) --check src/energia/ui/assets/imports.js
	$(NODE) --check src/energia/ui/assets/core.js
	$(NODE) --check src/energia/ui/assets/charts.js
	$(NODE) --test tests/*.test.cjs

db-init:
	PYTHONPATH=src $(PYTHON) -m energia.storage --database "$(DB_PATH)"

demo:
	PYTHONPATH=src $(PYTHON) -m energia.demo --output "$(DEMO_DIR)"
