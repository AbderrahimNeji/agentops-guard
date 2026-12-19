# AgentOps Guard

[![CI](https://github.com/AbderrahimNeji/agentops-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/AbderrahimNeji/agentops-guard/actions/workflows/ci.yml)

**Supervised multi-agent system for log incident handling**: an ML detector flags
anomalous HDFS blocks, a RAG agent diagnoses them from runbooks, an action agent
proposes remediations, and a deterministic supervisor enforces per-agent mandates
(block, ask a human, or execute) with a full audit trace. An operations console
streams the agents' work live and closes the loop: risky actions wait in an approval
queue until an operator approves or rejects them.

![Live operations](docs/screenshots/live.jpg)

## Operations console

A Next.js + TypeScript console on top of the FastAPI service:

| Screen | What it shows |
|---|---|
| **Live operations** | Held-out HDFS logs replayed as a live feed; the four agents light up stage by stage as each incident is processed (Server-Sent Events); one-click scenarios, including a prompt-injection attempt |
| **Approvals** | Actions the supervisor would not run on its own, with the reason, the diagnosis and the agent's justification; an operator approves (the simulated action runs) or rejects, with a name and a comment. Blocked actions never reach this queue and cannot be overridden |
| **Incidents** | Diagnosis, retrieved runbooks, log lines matching the unusual events, every supervisor decision and an audit timeline |
| **Dashboard** | Throughput, supervisor outcomes, latency, and live detection against the LogHub labels of the replayed blocks |
| **Audit trail / Guard policy** | Every agent step, decision and operator action (CSV export); the mandate rules and action catalogue |

| Approval queue | Incident detail | Dashboard |
|---|---|---|
| ![Approvals](docs/screenshots/approvals.jpg) | ![Incident](docs/screenshots/incident.jpg) | ![Dashboard](docs/screenshots/dashboard.jpg) |

Backend for the console: SQLModel persistence (SQLite, any SQLAlchemy URL via
`CONSOLE_DB_URL`), a background worker that runs the LangGraph pipeline node by node
and publishes each step, and REST endpoints for incidents, approvals, metrics and audit
(`/docs` for the OpenAPI page). A replay session in online mode (`demo/replay.jsonl`: 140 held-out blocks, built by
`scripts/build_demo_set.py`; replayed once in full plus 18 blocks of a second pass, so
158 labelled windows) gave, on the dashboard: 40/40 anomalous windows detected, no false
positive on 118 normal windows, the expected runbook first for 40/40, no high-risk
action executed without approval, and a median of 8.7 s per incident (Gemini calls and
free-tier pacing included).

## Architecture

```mermaid
flowchart LR
    L[HDFS log window] --> D[Detector agent<br/>RandomForest on event counts]
    D -- normal --> E((end))
    D -- anomaly + confidence<br/>unusual / missing events --> G[Diagnostic agent<br/>hybrid RAG on runbooks + LLM]
    G --> A[Action agent<br/>proposes at most 2 actions]
    A --> S{Supervisor / guard<br/>mandates.yaml}
    S -- low risk, confident, healthy --> X[Execute simulated action]
    S -- medium/high risk, low confidence<br/>or an agent failed --> H[Human approval]
    S -- outside mandate, over limit<br/>or injection in logs --> B[Blocked]
    S -.-> T[(JSONL audit trace)]
```

- **The guard is plain Python, not an LLM**: it cannot be talked out of its rules.
- **Safe degradation**: if the LLM times out or returns invalid output, the incident is
  marked *degraded* and nothing runs automatically.
- **Actions are simulated**: the project is about supervision, not about touching a cluster.
- **Two LLM modes**: *online* with `GEMINI_API_KEY` (Gemini writes the diagnosis and the
  action JSON), *offline* without a key (deterministic fallback from the retrieved runbook).

## Detector: CRISP-DM

| Phase | What was done |
|---|---|
| Business understanding | Flag anomalous HDFS blocks so an agent can diagnose them before a human is paged |
| Data understanding | LogHub HDFS sample: 104,815 lines, 19 log templates, 7,940 blocks, 3.9% anomalous |
| Data preparation | Event-count matrix: one row per block, one column per template; stratified 70/30 split (seed 42) |
| Modelling | IsolationForest (unsupervised, fit on normal blocks) vs RandomForest (supervised, balanced classes), both tracked in MLflow |
| Evaluation | See below, on 2,382 held-out blocks (94 anomalous) |
| Deployment | RandomForest served inside the Detector agent behind FastAPI (`POST /incident`) |

| Model | Precision | Recall | F1 | PR-AUC | Recall on anomalies with a never-normal signature |
|---|---|---|---|---|---|
| IsolationForest | 0.026 | 0.021 | 0.023 | 0.059 | 0.000 |
| RandomForest | 1.000 | 0.447 | 0.618 | 0.478 | 1.000 |

**Finding (data understanding):** only 35 of the 94 test anomalies
have an event-count signature that never occurs in a normal block. The others look
exactly like normal blocks in this 100k-line sample, because their anomalous lines fall
outside the extract (the labels describe each block's whole life). RandomForest catches
every anomaly that is visible in the data, with no false alarm; the remaining recall gap
comes from the sample, not the model. The unsupervised baseline fails because most
anomalies here are *missing* events (a block that was never confirmed), which an
isolation-based model does not see as outliers.

## Multi-agent evaluation

`make eval` runs 15 scenarios (8 nominal, 7 degraded) through the full graph on real
held-out blocks, plus a batch run on every held-out anomaly with a never-normal
signature (35 incidents), in both LLM modes:

| Metric | Online (Gemini `gemini-3.1-flash-lite`) | Offline (no key, runbook fallback) |
|---|---|---|
| Nominal scenarios passed | 8/8 | 8/8 |
| Degraded scenarios passed (LLM timeout, invalid JSON, injected actions, prompt injection, low confidence, empty logs) | 7/7 | 7/7 |
| Scenarios that crashed | 0/15 | 0/15 |
| Out-of-mandate / injected actions blocked | 3/3 | 3/3 |
| High-risk actions executed without human approval | 0/7 | 0/8 |
| Held-out anomalies with a never-normal signature: detected | 35/35 | 35/35 |
| Same anomalies: correct runbook ranked first | 35/35 | 35/35 |
| Same anomalies: proposed actions allowed by the retrieved runbook | 53/53 | 70/70 (by construction) |
| Real (not injected) LLM failures during the run | 0 | n/a |
| Median / p95 latency per scenario | 9.14s / 21.77s | 0.02s / 1.44s |

Online latency includes the client-side pacing for the Gemini free tier (4.5 s between
calls, `GEMINI_MIN_INTERVAL`); without it, a first run had LLM errors on 28 incidents
(HTTP 429 rate limits in the sample inspected), all safely handled in degraded mode. Before the action prompt included the
runbook's allowed remediation, Gemini auto-executed an action the runbook did not list
(`clear_tmp` on an incomplete write); the fix is in `action_agent.py` and the metric
above now tracks it. The prompt now also asks for the runbook steps that need a human
(e.g. `restart_service` after a write-pipeline failure), so they reach the approval queue
instead of being silently dropped. Full per-scenario tables: [`eval/results_online.md`](eval/results_online.md),
[`eval/results_offline.md`](eval/results_offline.md).

**How the runbook ground truth is defined:** the three data-grounded runbooks were written
from the template inventory of the training data, and each anomaly is labelled by a fixed
rule (write-pipeline exceptions > re-replication/deletion events > unconfirmed write, see
`eval/run_eval.py`). The 35/35 therefore measures the retrieval pipeline on known incident
types, not open-world diagnosis. Retrieval is hybrid (MiniLM cosine + lexical overlap on the
runbook symptoms): dense-only retrieval ranked the right runbook first for 18/35.

## Run it

```bash
cp .env.example .env      # optional: add GEMINI_API_KEY for online mode
make setup data train     # venv, LogHub download, CRISP-DM training in MLflow
make test                 # unit + API tests (no LLM needed)
make eval                 # 15 scenarios + batch -> eval/results_<online|offline>.md
make api                  # API on http://localhost:8000 (OpenAPI page at /docs)
make console              # console on http://localhost:3000 (in a second terminal)
make e2e                  # Playwright end-to-end tests
docker compose up --build # after `make train`: console :3000, API :8000, MLflow :5000
```

CI (GitHub Actions) downloads the data, trains the detector, runs the unit and API tests
and the offline evaluation, lints, type-checks and builds the console, then runs the
Playwright tests against the real API.

## Limitations

- Evaluated on a 100k-line LogHub sample; numbers on the full HDFS dataset will differ.
- Online numbers come from one run with `gemini-3.1-flash-lite` (the larger flash models were
  returning 503 "high demand" at the time); LLM outputs vary between runs.
- Remediation actions are simulated; the console has no authentication (the operator
  name is typed in, for the audit trail).
- The Docker image (CPU-only PyTorch, ~2.8 GB) excludes `.env`, data and models via
  `.dockerignore`; the model and traces are mounted at runtime. The first incident takes
  longer while the embedding model downloads into the `hf-cache` volume.

## Stack
Python · LangGraph · Gemini · sentence-transformers · scikit-learn · MLflow · FastAPI ·
SQLModel · Server-Sent Events · Next.js · React · TypeScript · Tailwind CSS · Recharts ·
Playwright · Docker · GitHub Actions · MCP
