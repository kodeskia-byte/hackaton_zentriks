.PHONY: test up down smoke demo

PY := .venv/bin/python

test:
	cd backend && ../$(PY) -m pytest
	cd tools-demo && ../$(PY) -m pytest
	cd agent-demo && ../$(PY) -m pytest
	cd sdk && PYTHONPATH=. ../$(PY) -m pytest
	cd frontend && npm test && npm run build

up:
	docker compose up --build -d

down:
	docker compose down

smoke:
	$(PY) scripts/smoke_test.py

demo:
	$(PY) scripts/run_demo.py
