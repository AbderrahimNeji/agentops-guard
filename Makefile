.PHONY: setup data train api eval test mcp

setup:            ## Create venv + install deps
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

data:             ## Download LogHub HDFS sample + labels
	.venv/bin/python scripts/download_data.py

train:            ## CRISP-DM: prepare data, train + compare models, log to MLflow
	PYTHONPATH=src .venv/bin/python -m agentops_guard.ml.train

api:              ## Run the FastAPI service on :8000
	PYTHONPATH=src .venv/bin/uvicorn agentops_guard.api.main:app --reload

eval:             ## Run all scenarios -> eval/results_<online|offline>.md
	PYTHONPATH=src .venv/bin/python eval/run_eval.py

test:
	PYTHONPATH=src .venv/bin/pytest -q

mcp:              ## (bonus) expose tools as an MCP server
	PYTHONPATH=src .venv/bin/python -m agentops_guard.tools.mcp_server
