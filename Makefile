.PHONY: test up down smoke demo dev verify flows

PY := .venv/bin/python

test:
	cd backend && ../$(PY) -m pytest
	cd tools-demo && ../$(PY) -m pytest
	cd agent-demo && ../$(PY) -m pytest
	cd sdk && PYTHONPATH=. ../$(PY) -m pytest
	cd flows && ../$(PY) -m pytest
	cd frontend && npm test && npm run build

up:
	docker compose up --build -d

down:
	docker compose down

smoke:
	$(PY) scripts/smoke_test.py

demo:
	$(PY) scripts/run_demo.py

# Flujos Playwright: make flows FLOW=dummy_shop_checkout (lee DUMMY_URL, INGEST_SECRET y EXT_* de .env)
FLOW ?= dummy_shop_checkout
flows:
	@eval "$$(sed -e 's/\r$$//' -e '/^[[:space:]]*#/d' -e '/^[[:space:]]*$$/d' -e 's/^/export /' .env)"; \
	PYTHONPATH=flows $(PY) -m zentriks_flows run flows/definitions/$(FLOW).yaml

# Verificación de punta a punta (servicios arriba con `make dev`). DUMMY_URL opcional.
verify:
	$(PY) scripts/verify_all.py --out data/verify-report.json $(if $(DUMMY_URL),--dummy-url $(DUMMY_URL),)

# Levanta tools-demo (8082), agent-demo (8081) y backend (8000) en segundo plano y
# el frontend (5173) en primer plano. Ctrl+C detiene todo. Logs en data/*.log.
dev:
	@test -f .env || { cp .env.example .env && sed -i.bak "s/REEMPLAZAR_CON_VALOR_ALEATORIO/$$($(PY) -c 'import secrets; print(secrets.token_hex(32))')/" .env && rm -f .env.bak && echo ".env creado desde .env.example con un INGEST_SECRET aleatorio"; }
	@mkdir -p data
	@eval "$$(sed -e 's/\r$$//' -e '/^[[:space:]]*#/d' -e '/^[[:space:]]*$$/d' -e 's/^/export /' .env)"; \
	PYTHONPATH=tools-demo $(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8082 > data/tools-demo.log 2>&1 & echo $$! > data/tools-demo.pid; \
	PYTHONPATH=agent-demo INGEST_URL=http://127.0.0.1:8000/api/v1/ingest/spans $(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8081 > data/agent-demo.log 2>&1 & echo $$! > data/agent-demo.pid; \
	PYTHONPATH=backend $(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > data/backend.log 2>&1 & echo $$! > data/backend.pid; \
	trap 'kill $$(cat data/tools-demo.pid data/agent-demo.pid data/backend.pid) 2>/dev/null' EXIT INT TERM; \
	echo "API http://127.0.0.1:8000/api/v1/health · Consola http://127.0.0.1:5173/app/demo"; \
	cd frontend && npm run dev
