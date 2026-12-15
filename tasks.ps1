# Windows equivalents of the Makefile targets.  Usage: .\tasks.ps1 test   (run inside the conda env "credit-agent")
param([Parameter(Mandatory = $true)][ValidateSet("lint", "test", "run-local", "smoke", "render", "ingest")] [string]$Task)

switch ($Task) {
  "lint" { python -m ruff check . }
  "test" { python -m pytest }
  "render" { python -m scripts.render_policy }
  "ingest" { python -m scripts.ingest_kb }
  "smoke" { python -m pytest -m live tests/live -q }
  "run-local" {
    Start-Process -NoNewWindow python -ArgumentList "-m", "uvicorn", "los.main:app", "--port", "8001"
    Start-Process -NoNewWindow python -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000", "--workers", "1"
    python -m streamlit run ui/app.py --server.port 8501
  }
}
