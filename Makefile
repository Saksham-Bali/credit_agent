# On Windows without make, use the equivalent commands in tasks.ps1.
PY ?= python

.PHONY: lint test run-local smoke render ingest eval report

lint:
	$(PY) -m ruff check .

test:
	$(PY) -m pytest

render:
	$(PY) -m scripts.render_policy

ingest:
	$(PY) -m scripts.ingest_kb

run-local:
	$(PY) -m uvicorn los.main:app --port 8001 &
	$(PY) -m uvicorn app.main:app --port 8000 --workers 1 &
	$(PY) -m streamlit run ui/app.py --server.port 8501

smoke:
	$(PY) -m pytest -m live tests/live -q

eval:
	$(PY) -m eval.run --set dev --system S1

report:
	$(PY) -m eval.report
