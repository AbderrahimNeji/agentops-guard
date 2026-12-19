.PHONY: open-world full-scale judge retrain setup data train api console eval test e2e mcp db-upgrade db-revision

setup:            ## Create venv + install deps
	python3 -m venv .venv && .venv/bin/pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt

data:             ## Download LogHub HDFS sample + labels
	.venv/bin/python scripts/download_data.py

train:            ## CRISP-DM: prepare data, train + compare models, log to MLflow
	PYTHONPATH=src .venv/bin/python -m agentops_guard.ml.train

full-scale:       ## Full LogHub HDFS_v1 experiment (575k blocks, count models + DeepLog-style LSTM)
	@test -f data/full/HDFS_v1.zip || (mkdir -p data/full && curl -L --retry 5 -o data/full/HDFS_v1.zip "https://zenodo.org/api/records/8196385/files/HDFS_v1.zip/content")
	PYTHONPATH=src .venv/bin/python -m agentops_guard.ml.full_scale

open-world:       ## Unknown-incident evaluation (35 failures no runbook covers): make open-world label=after
	PYTHONPATH=src:. .venv/bin/python eval/open_world_eval.py --label $(or $(label),run) $(if $(JUDGE_MODEL),--judge,)

judge:            ## LLM-as-judge of the diagnoses (needs GEMINI_API_KEY and JUDGE_MODEL)
	PYTHONPATH=src:. .venv/bin/python eval/judge_diagnoses.py

retrain:          ## Retrain the detector with operator labels from the console (add PROMOTE=1 to deploy)
	PYTHONPATH=src .venv/bin/python -m agentops_guard.ml.feedback_retrain $(if $(PROMOTE),--promote,)

api:              ## Run the FastAPI service on :8000
	PYTHONPATH=src .venv/bin/uvicorn agentops_guard.api.main:app --reload

console:          ## Run the operations console on :3000 (needs `make api`)
	npm --prefix web install && npm --prefix web run dev

eval:             ## Run all scenarios -> eval/results_<online|offline>.md
	PYTHONPATH=src .venv/bin/python eval/run_eval.py

test:
	PYTHONPATH=src .venv/bin/pytest -q

e2e:              ## Playwright end-to-end tests (starts its own API + console)
	cd web && npx playwright test

db-upgrade:       ## Apply console database migrations (CONSOLE_DB_URL, default SQLite)
	PYTHONPATH=src .venv/bin/alembic upgrade head

db-revision:      ## Autogenerate a migration after changing console/db.py: make db-revision m="message"
	PYTHONPATH=src .venv/bin/alembic revision --autogenerate -m "$(m)"

mcp:              ## (bonus) expose tools as an MCP server
	PYTHONPATH=src .venv/bin/python -m agentops_guard.tools.mcp_server
