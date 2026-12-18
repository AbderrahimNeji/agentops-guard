from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="AgentOps Guard")


class IncidentIn(BaseModel):
    log_lines: list[str]


@app.get("/health")
def health() -> dict:
    from agentops_guard.agents.llm import llm_mode
    return {"status": "ok", "llm_mode": llm_mode()}


@app.post("/incident")
def handle_incident(body: IncidentIn) -> dict:
    from agentops_guard.agents.graph import run_incident  # lazy: heavy imports
    return run_incident(body.log_lines)
