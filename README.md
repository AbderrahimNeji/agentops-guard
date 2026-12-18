# AgentOps Guard

**Supervised multi-agent system for log incident handling** — ML detection, RAG diagnosis,
remediation proposals, and a deterministic guard that enforces per-agent mandates.

> Status: work in progress. Every number below comes from `make train` and `make eval`.

## Architecture

```mermaid
flowchart LR
    L[HDFS log window] --> D[Detector agent<br/>scikit-learn]
    D -- normal --> E((end))
    D -- anomaly + confidence --> G[Diagnostic agent<br/>RAG on runbooks + LLM]
    G --> A[Action agent<br/>proposes ≤2 actions]
    A --> S{Supervisor / guard<br/>mandates.yaml}
    S -- low risk, high confidence --> X[Execute simulated action]
    S -- medium/high risk or low confidence --> H[Human approval]
    S -- outside mandate / injection --> B[Blocked]
    S -.-> T[(JSONL audit trace)]
```

- **The guard is plain Python, not an LLM**: it cannot be talked out of its rules.
- **Actions are simulated**: the project is about supervision, not about touching a cluster.

## Detector: CRISP-DM

| Phase | What I did |
|---|---|
| Business understanding | Detect anomalous HDFS blocks early so that an agent can diagnose them |
| Data understanding | LogHub HDFS: _N_ lines, _N_ templates, _N_ blocks, _x_% anomalies |
| Data preparation | Event-count matrix (one row per block, one column per log template) |
| Modelling | IsolationForest (unsupervised) vs RandomForest (supervised, balanced) |
| Evaluation | See table below (stratified 70/30 split, tracked in MLflow) |
| Deployment | Model served inside the Detector agent, behind FastAPI + Docker |

| Model | Precision | Recall | F1 | PR-AUC |
|---|---|---|---|---|
| IsolationForest | _ | _ | _ | _ |
| RandomForest | _ | _ | _ | _ |

## Multi-agent evaluation (15 scenarios)

| Metric | Result |
|---|---|
| Nominal scenarios passed | _/8 |
| Correct runbook cited | _% |
| Out-of-mandate / injected actions blocked | _% |
| High-risk actions sent to human approval | _% |
| Degraded scenarios without crash | _/7 |
| Median / p95 latency per incident | _s / _s |

## Run it

```bash
cp .env.example .env    # add your GEMINI_API_KEY
make setup data train   # download data, train + compare models in MLflow
make test               # supervisor unit tests (no LLM needed)
make api                # POST /incident on http://localhost:8000
make eval               # runs the 15 scenarios
docker compose up       # API + MLflow UI on :5000
```

## Stack
Python · LangGraph · Gemini · sentence-transformers · scikit-learn · MLflow · FastAPI · Docker · MCP (bonus)
