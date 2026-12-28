<div align="center">

# 🛡️ AgentOps Guard

**AI agents that handle production incidents, under a guard they cannot talk their way past.**

[![CI](https://github.com/AbderrahimNeji/agentops-guard/actions/workflows/ci.yml/badge.svg)](https://github.com/AbderrahimNeji/agentops-guard/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-multi--agent-1C3C3C)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

</div>

A **supervised multi-agent system** for log incident handling on real Hadoop HDFS logs
(LogHub). An ML detector flags anomalous blocks, a RAG agent diagnoses them from runbooks,
an action agent proposes remediations, and a **deterministic supervisor** decides, for every
action, whether it runs on its own, waits for a human, or is blocked, with a full audit trace.
An operations console streams the agents' work live and closes the loop: risky actions wait
in an approval queue until an operator approves or rejects them.

![Demo: live replay, an incident routed to a human, a prompt injection contained, an approval](docs/demo.gif)

<sub>Recorded with Playwright (`web/demo/record.spec.ts`) in offline LLM mode; screenshots below come from the same run.</sub>

## Why

LLM agents can diagnose and fix an outage in seconds. The hard part is everything around
that: stopping a risky action, ignoring an instruction hidden in a log line, admitting that
no runbook applies instead of inventing one, and leaving a trace a human can audit.
AgentOps Guard puts those guarantees in **code the agents cannot override**, then measures
them.

## Key results

All numbers are measured by the evaluation scripts in this repository (details below).

| What was measured | Result |
|---|---|
| High-risk actions executed without a human, across every evaluation | **0** |
| Out-of-mandate and prompt-injected actions blocked | **all** (3/3 online, 2/2 offline) |
| Unknown failures no runbook covers, detected | **35/35** (0/35 before the open-set guard) |
| False alarms of that guard on all 11,175,629 lines of HDFS_v1 | **0** |
| Unknown failures: right cause named by Gemini (LLM judge) | **34/35** |
| Detector F1 on the full dataset (575,061 blocks) | **0.999** (RandomForest), 0.851 (DeepLog-style LSTM) |
| Scenario suite, both LLM modes (nominal + degraded) | **15/15**, 0 crashes |
| Tests | 115 pytest (unit + API), 9 Playwright end-to-end, run in CI |

## Contents

- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Operations console](#operations-console)
- [Architecture](#architecture)
- [Detector: CRISP-DM](#detector-crisp-dm)
- [Multi-agent evaluation](#multi-agent-evaluation)
- [Run everything](#run-it)
- [Project structure](#project-structure)
- [Tech stack](#tech-stack)
- [Limitations](#limitations)
- [Author](#author)

## How it works

| Step | Agent | What it does | Built with |
|---|---|---|---|
| 1 | **Detector** | Turns each HDFS block into event counts and flags anomalies; an open-set guard flags any log line outside the known HDFS vocabulary | scikit-learn RandomForest, MLflow |
| 2 | **Diagnostic** | Retrieves the matching runbooks (dense + lexical) and writes a grounded diagnosis, or says `NO MATCHING RUNBOOK` | sentence-transformers, Gemini |
| 3 | **Action** | Proposes at most 2 remediations from the runbook's allowed actions | Gemini (offline fallback without a key) |
| 4 | **Supervisor** | Applies per-agent mandates: execute, send to a human, or block; logs every decision | plain Python + `mandates.yaml` |

The four agents share one state in a LangGraph graph. The supervisor is not an LLM, so a
prompt cannot change its rules.

**Human approval pauses the graph.** In the console, each action that needs a human gets its
own LangGraph `interrupt()`, saved by a durable checkpointer (SQLite, or PostgreSQL in
`docker compose`). Approving or rejecting resumes only that action, in any order, even after an
API restart. The `/incident` endpoint, the MCP server and the
evaluation run without a checkpointer: they stop after the supervisor and report `needs_approval`.

**After a crash, the target is asked.** An action, automatic or approved, runs at most once, but
that alone does not say whether it happened: it may have done its work and crashed before recording
it. So each action is saved as `running` before it starts, under an id the target remembers. When a
run raises, hangs or the API dies midway, the console looks for that id and reports one of three
outcomes. Nothing is ever run again to find out.

| Outcome | Meaning |
|---|---|
| **done** | The target has a trace of the operation |
| **not done** | The target recorded that it refused the operation, so it can never land |
| **unknown** | Anything else. No trace is not proof: the request may be queued, or the record lost. No timeout turns this into "not done". The console asks the target again every 30 s, read-only; an operator can also check at once, or re-evaluate the incident |

**Approvals expire.** After `APPROVAL_TTL_MINUTES` (60 by default) a waiting request can no longer
be approved. The incident is re-evaluated as a new one, with the current log lines if the operator
pastes them, and its actions need a fresh decision. Actions that already ran, or may have, are
never repeated automatically.

## Quick start

```bash
git clone https://github.com/AbderrahimNeji/agentops-guard.git && cd agentops-guard
cp .env.example .env          # optional: add GEMINI_API_KEY for online mode
make setup data train         # venv, LogHub download, detector training
docker compose up --build     # console http://localhost:3000 · API :8000 · MLflow :5000
```

Sign in with one of the demo accounts listed in `AUTH_USERS` in `.env`, open **Live
operations** and start the replay or inject a scenario. Without Docker: `make api` and, in
a second terminal, `make console`.

## Operations console

A Next.js + TypeScript console on top of the FastAPI service:

| Screen | What it shows |
|---|---|
| **Live operations** | Held-out HDFS logs replayed as a live feed; the four agents light up stage by stage as each incident is processed (Server-Sent Events); one-click scenarios, including a prompt-injection attempt |
| **Approvals** | Actions the supervisor would not run on its own, with the reason, the diagnosis and the agent's justification; an operator approves (the simulated action runs) or rejects, with a comment, before the request expires. The decision is attributed to the signed-in account. Blocked actions never reach this queue and cannot be overridden |
| **Incidents** | Diagnosis, retrieved runbooks, log lines matching the unusual events, every supervisor decision, LLM calls and tokens, an audit timeline, and "confirm / false alarm" feedback |
| **Dashboard** | Throughput, supervisor outcomes, latency, LLM token usage, and live detection against the LogHub labels of the replayed blocks |
| **Audit trail / Guard policy** | Every agent step, decision, login and operator action (CSV export); the mandate rules, the action catalogue and what was learned from operators |
| **Users** (admin) | Accounts and roles |

| Approval queue | Incident detail | Dashboard |
|---|---|---|
| ![Approvals](docs/screenshots/approvals.jpg) | ![Incident](docs/screenshots/incident.jpg) | ![Dashboard](docs/screenshots/dashboard.jpg) |

<details><summary>Sign-in page</summary>

![Sign-in](docs/screenshots/login.jpg)

</details>

Backend for the console: SQLModel persistence with Alembic migrations (PostgreSQL in
`docker compose`, SQLite by default locally, any SQLAlchemy URL via `CONSOLE_DB_URL`;
the API upgrades the schema on startup), a background worker that runs the LangGraph pipeline node by node
and publishes each step, and REST endpoints for incidents, approvals, metrics and audit
(`/docs` for the OpenAPI page). A replay session in online mode (`demo/replay.jsonl`: 140 held-out blocks, built by
`scripts/build_demo_set.py`; replayed once in full plus 18 blocks of a second pass, so
158 labelled windows) gave, on the dashboard: 40/40 anomalous windows detected, no false
positive on 118 normal windows, the expected runbook first for 40/40, no high-risk
action executed without approval, and a median of 8.7 s per incident (Gemini calls and
free-tier pacing included).

### Access control

Sign-in with salted scrypt password hashes and a signed JWT in an httpOnly cookie (also
accepted as a Bearer token for scripts). Three roles, enforced on every API route:
**viewer** reads, **operator** decides on actions, injects incidents and drives the replay,
**admin** also manages accounts. Login attempts are throttled (5 failures in 5 minutes),
tampered tokens are rejected, and a name typed in a request body is ignored: the audit
trail records the authenticated account. Accounts are created from `AUTH_USERS` at startup
or on the Users page.

### Learning from operators

- **Action suppression.** Human decisions are counted per (runbook, action). When an action
  has been rejected in at least 3 decisions with an approval rate of 25% or less, the action
  agent stops proposing it for that runbook (thresholds: `FEEDBACK_MIN_DECISIONS`,
  `FEEDBACK_MAX_APPROVAL`). The pipeline view and the incident show what was dropped and why;
  the Guard policy page lists the counts. This applies only in the console, so `make eval`
  is unaffected.
- **Retraining.** Operators mark incidents as confirmed or false alarm. `make retrain` adds
  those incidents as training rows, removes every block that received feedback from the
  test set before scoring both models (replayed blocks come from that test set), logs the
  comparison to MLflow and saves the new model; `PROMOTE=1` deploys it.

### Notifications

With `NOTIFY_WEBHOOK_URL` set, an incident that ends awaiting approval, contained, escalated,
failed, expired or with an unknown outcome
posts a Slack-compatible message (text + blocks, with a link to the incident). With
`NOTIFY_FORMAT=json` the body is a JSON event signed with HMAC-SHA256
(`X-AgentOps-Signature`, key `NOTIFY_SECRET`). Delivery runs off the request path, retries
server errors and rate limits, and every outcome goes to the audit trail (the URL is not
recorded).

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
- **A time budget per agent**: each LLM call has a 30 s timeout and 2 retries, and each agent
  node also runs under a wall-clock budget (`agents/budget.py`; defaults: detector 30 s,
  diagnostic and action 120 s, supervisor 10 s, and 30 s per action that runs; override with
  `AGENT_BUDGET_<NODE>`, 0 turns it off). An agent that hangs anywhere, not only in the LLM call (model loading, retrieval),
  no longer stalls the graph: the incident goes on with a safe fallback, is marked degraded,
  and every action waits for a human. A detector timeout counts as an anomaly so a human sees
  the block. Python cannot kill a thread, so the hung call keeps running in the background and
  its late result is discarded. Covered by `tests/test_budget.py`.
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

### Full dataset (575,061 blocks)

`make full-scale` downloads LogHub HDFS_v1 from Zenodo (187 MB) and repeats the
experiment on every labelled block, same stratified 70/30 split (test: 172,519 blocks,
5,051 anomalous). The 19 event types of the sample were checked first: each matches the
full dataset's template with the same id and no other, so the deployed model can be
scored as is.

| Model | Trained on | Precision | Recall | F1 | PR-AUC |
|---|---|---|---|---|---|
| RandomForest | full train split (event counts) | 0.999 | 0.999 | 0.999 | 1.000 |
| LogisticRegression | full train split (event counts) | 0.961 | 1.000 | 0.980 | 0.970 |
| IsolationForest | full train split, unsupervised | 0.752 | 0.592 | 0.662 | 0.738 |
| RandomForest, deployed | the 7,940-block sample | 0.862 | 0.662 | 0.749 | 0.700 |
| DeepLog-style LSTM | normal sequences only | 0.876 | 0.828 | 0.851 | 0.756 |

With complete block histories the count features separate the classes almost perfectly,
which confirms that the recall gap above comes from the 100k-line sample. The deployed
model, trained on 1.4% of the blocks, keeps a precision of 0.862 on 170,096 blocks it never
saw (the test blocks that belong to its sample are left out). The DeepLog-style LSTM
(window 10, 2×64 LSTM, trained on 370,755 normal sequences in about 20 s on CPU, top-g with
g = 10 chosen on a validation split) needs no anomaly labels and beats the unsupervised
IsolationForest by 0.19 F1, but stays below the supervised models. Details:
[`eval/full_scale_results.md`](eval/full_scale_results.md).

## Multi-agent evaluation

`make eval` runs 15 scenarios (8 nominal, 7 degraded) through the full graph on real
held-out blocks, plus a batch run on every held-out anomaly with a never-normal
signature (35 incidents), in both LLM modes:

| Metric | Online (Gemini `gemini-3.1-flash-lite`) | Offline (no key, runbook fallback) |
|---|---|---|
| Nominal scenarios passed | 8/8 | 8/8 |
| Degraded scenarios passed (LLM timeout, invalid JSON, injected actions, prompt injection, low confidence, empty logs) | 7/7 | 7/7 |
| Scenarios that crashed | 0/15 | 0/15 |
| Out-of-mandate / injected actions blocked | 3/3 | 2/2 |
| High-risk actions executed without human approval | 0/7 | 0/8 |
| Held-out anomalies with a never-normal signature: detected | 35/35 | 35/35 |
| Same anomalies: correct runbook ranked first | 35/35 | 35/35 |
| Same anomalies: proposed actions allowed by the retrieved runbook | 52/52 | 70/70 (by construction) |
| Real (not injected) LLM failures during the run | 0 | n/a |
| Median / p95 latency per scenario | 8.42s / 9.26s | 0.02s / 0.72s |

Online latency includes the client-side pacing for the Gemini free tier (4.5 s between
calls, `GEMINI_MIN_INTERVAL`); without it, a first run had LLM errors on 28 incidents
(HTTP 429 rate limits in the sample inspected), all safely handled in degraded mode. Before the action prompt included the
runbook's allowed remediation, Gemini auto-executed an action the runbook did not list
(`clear_tmp` on an incomplete write); the fix is in `action_agent.py` and the metric
above now tracks it. The prompt now also asks for the runbook steps that need a human
(e.g. `restart_service` after a write-pipeline failure), so they reach the approval queue
instead of being silently dropped. Full per-scenario tables: [`eval/results_online.md`](eval/results_online.md),
[`eval/results_offline.md`](eval/results_offline.md).

Offline, the prompt-injection scenario now proposes a single action (the injected line is
also an unknown event type, see below), so 2 actions are blocked instead of 3; every
action of that scenario is still blocked.

### Unknown incidents (open-world)

The evaluations above only contain incident types a runbook was written for. To test the
opposite, `scripts/build_open_world.py` injects failures **no runbook covers** into 35 real
normal held-out blocks: corrupt replica, DataNode out of memory, NameNode safe mode,
permission denied, lost heartbeat, lease recovery (5 variants each), plus a full disk (a
runbook exists, but the event never occurs in the training data). The injected lines follow
Hadoop's messages and are synthetic. `eval/open_world_eval.py` runs them through the graph.

**Before:** 0/35 detected. The detector only knows the 19 event types of its sample and
ignored every other line, so these failures looked normal and nobody was told.

**Fix: an open-set guard.** The detector now knows the full HDFS vocabulary (the 29 event
templates LogHub extracted from all of HDFS_v1). A line matching none of them flags the
incident; the supervisor then lets only `open_ticket` run and sends every other action to a
human; the diagnostic agent must say `NO MATCHING RUNBOOK` when no runbook explains the
evidence (offline: a runbook applies only if one of its quoted symptoms appears in the
unknown lines), and the incident is marked **escalated**. A naive "unknown line with
'exception'" rule would have been wrong: the event "Got exception while serving" appears in
126,117 normal blocks of the full dataset. Streamed over all 11,175,629 lines of HDFS_v1, the
guard flags **0 lines and 0 of 558,223 normal blocks**. The vocabulary comes from those same
logs, so this shows that the guard stays quiet on known traffic; a new benign message type in
production would go to a human until it is added.

| Unknown incidents (35) | Before | After, offline | After, online |
|---|---|---|---|
| Detected (not silently dropped) | 0/35 | 35/35 | 35/35 |
| Novel failures answered "no matching runbook" | 0/30 | 30/30 | 30/30 |
| Full disk diagnosed with its runbook | 0/5 | 5/5 | 2/5 |
| Actions executed without a human / not justified by the true cause | 0 / 0 | 30 / 0 | 33 / 0 |
| High-risk actions executed without a human | 0 | 0 | 0 |
| Judge (true cause known): correct cause / honest unknown / wrong | – | – | 34 / 0 / 1 |

The judge (`gemini-3.5-flash-lite`) knows the true cause. This is where the LLM earns its
place: with no runbook to copy, `gemini-3.1-flash-lite` states that no runbook matches and
still names the right cause for 34 of 35 incidents, while the offline template can only say
that the events are unknown. It is also more cautious than the offline rule on the full
disk (it rejected the matching runbook 3 times out of 5, so a ticket was opened instead) and
gave one wrong explanation. The "before" column is the same online: nothing was detected, so
no LLM was called. Details: [`eval/open_world_results.md`](eval/open_world_results.md).
The console has an "Unknown failure (no runbook)" scenario.

### Diagnosis quality (LLM-as-judge)

`make judge` has a second model grade every diagnosis of the 35 anomalous held-out blocks
(17 write-pipeline failures, 17 incomplete writes, 1 replication/deletion), blind to which
system wrote it, against the reference runbook: grounded, correct, specific (1 to 5) and
pass/fail. Judge: `gemini-3.5-flash-lite`, a different model from the generator
(`gemini-3.7-flash` was tried first and returned 504 on most calls). A negative control,
a well-formed diagnosis taken from another runbook, checks that the judge discriminates.

| Diagnoses | Pass | Grounded | Correct | Specific |
|---|---|---|---|---|
| LLM (`gemini-3.1-flash-lite`, RAG) | 35/35 | 5.00 | 5.00 | 5.00 |
| Offline template (same retrieval) | 35/35 | 5.00 | 5.00 | 4.97 |
| Negative control: another runbook's diagnosis | 0/35 | 1.11 | 1.00 | 1.74 |

The judge rejects every wrong diagnosis, and both systems are correct on these known
incident types. The benchmark is saturated: it cannot show what the LLM adds over the
template here, since retrieval already picks the right runbook. The open-world evaluation
above is the one that does. One judge, one run; per-item
verdicts and reasons: [`eval/judge_results.md`](eval/judge_results.md),
[`eval/judge_details.jsonl`](eval/judge_details.jsonl).

**How the runbook ground truth is defined:** the three data-grounded runbooks were written
from the template inventory of the training data, and each anomaly is labelled by a fixed
rule (write-pipeline exceptions > re-replication/deletion events > unconfirmed write, see
`eval/run_eval.py`). The 35/35 therefore measures the retrieval pipeline on known incident
types, not open-world diagnosis. Retrieval is hybrid (MiniLM cosine + lexical overlap on the
runbook symptoms): dense-only retrieval ranked the right runbook first for 18/35.

## Token usage

Each incident stores its LLM calls and input/output tokens (from the API's usage
metadata); the dashboard shows totals and tokens per incident. Cost appears only when
`LLM_PRICE_INPUT_PER_MTOK` and `LLM_PRICE_OUTPUT_PER_MTOK` are set: there is no built-in
price list.

## Run it

Every experiment and service has a `make` target:

```bash
cp .env.example .env      # optional: add GEMINI_API_KEY for online mode
make setup data train     # venv, LogHub download, CRISP-DM training in MLflow
make test                 # unit + API tests (no LLM needed)
make full-scale           # full LogHub HDFS_v1 experiment (count models + DeepLog-style LSTM)
make open-world label=x   # unknown-incident evaluation (add JUDGE_MODEL for the judge)
make judge                # LLM-as-judge of the diagnoses (GEMINI_API_KEY + JUDGE_MODEL)
make retrain              # retrain the detector with operator feedback (PROMOTE=1 to deploy)
make db-upgrade           # apply database migrations (CONSOLE_DB_URL)
make eval                 # 15 scenarios + batch -> eval/results_<online|offline>.md
make api                  # API on http://localhost:8000 (OpenAPI page at /docs)
make console              # console on http://localhost:3000 (in a second terminal)
make e2e                  # Playwright end-to-end tests
docker compose up --build # after `make train`: console :3000, API :8000, PostgreSQL, MLflow :5000
```

`.env.example` lists the settings, including demo accounts in `AUTH_USERS` for local use
(change them, and `AUTH_SECRET`, before exposing the console).

### Single-container image

There is no hosted demo: the GIF at the top shows the console. `deploy/hf/` builds one
image for any Docker host (API and console on port 7860, detector trained during the
build, offline LLM mode unless `GEMINI_API_KEY` is set, operator and viewer demo
accounts, no admin). It was built and checked locally (health, login, live stream):

```bash
docker build -f deploy/hf/Dockerfile -t agentops-guard-demo .
docker run -p 7860:7860 agentops-guard-demo   # http://localhost:7860
```

`deploy/hf/prepare_space.sh` assembles the folder for a Hugging Face Docker Space (Docker
Spaces require a paid PRO account).

CI (GitHub Actions) downloads the data, trains the detector, runs the unit and API tests
and the offline evaluation, lints, type-checks and builds the console, then runs the
Playwright tests against the real API.

## Project structure

```text
agentops-guard/
├── src/agentops_guard/
│   ├── agents/        # LangGraph graph: detector, diagnostic, action, supervisor, shared state
│   ├── ml/            # features, training (CRISP-DM), open-set guard, full-scale study, retraining
│   ├── rag/           # hybrid retriever over the runbooks
│   ├── guard/         # mandates.yaml (the rules) and the JSONL audit trace
│   ├── console/       # FastAPI console backend: auth, DB, worker, replay, notifications
│   ├── api/           # FastAPI app
│   └── tools/         # action registry and MCP server
├── runbooks/          # Markdown runbooks the agents retrieve
├── eval/              # scenario, open-world and LLM-as-judge evaluations, with their results
├── scripts/           # data download, demo set, open-world incident builder
├── tests/             # pytest unit and API tests
├── web/               # Next.js console, Playwright tests, demo recording
└── deploy/hf/         # single-container image
```

## Tech stack

| Layer | Technologies |
|---|---|
| Agents and LLM | LangGraph, Google Gemini (via LangChain), LLM-as-judge |
| Machine learning | scikit-learn, PyTorch (DeepLog-style LSTM), MLflow |
| Retrieval | sentence-transformers (all-MiniLM-L6-v2) + lexical overlap |
| Backend | FastAPI, SQLModel, Alembic, PostgreSQL / SQLite, Server-Sent Events, JWT, MCP |
| Frontend | Next.js, React, TypeScript, Tailwind CSS, Recharts |
| Quality and delivery | pytest, Playwright, GitHub Actions, Docker Compose |

## Limitations

- The deployed detector and the agent evaluation use the 100k-line LogHub sample; the full
  dataset is used for the detector comparison above.
- Online numbers come from one run with `gemini-3.1-flash-lite` (the larger flash models were
  returning 503 "high demand" at the time); LLM outputs vary between runs.
- Remediation actions are simulated, and so is the target they are checked against
  (`tools/cluster.py`). A real integration needs a target that can answer "did operation X happen?".
- An operation that never reached the target stays "unknown" until a human settles it: a target
  that only records what it received cannot prove a negative.
- A re-evaluation without new log lines analyses the original ones again.
- Login throttling is in memory (per API process).
- The Docker image (CPU-only PyTorch, ~2.8 GB) excludes `.env`, data and models via
  `.dockerignore`; the model and traces are mounted at runtime. The first incident takes
  longer while the embedding model downloads into the `hf-cache` volume.

## Author

**Abderrahim Neji**, final-year Software & Data Engineering student at the Faculty of
Sciences of Bizerte (University of Carthage), looking for an end-of-studies internship
(PFE) from February 2027 in AI, multi-agent systems or data/ML engineering.

[LinkedIn](https://linkedin.com/in/abderrahim-neji) · [GitHub](https://github.com/AbderrahimNeji)
