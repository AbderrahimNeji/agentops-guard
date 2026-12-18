import uuid
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="AgentOps Guard")


class IncidentIn(BaseModel):
    log_lines: list[str]


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/incident")
def handle_incident(body: IncidentIn) -> dict:
    from agentops_guard.agents.graph import build_graph  # lazy: heavy imports
    state = {"incident_id": uuid.uuid4().hex[:8], "log_lines": body.log_lines, "errors": []}
    return build_graph().invoke(state)
