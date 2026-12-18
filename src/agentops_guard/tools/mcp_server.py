"""Expose the tools through MCP so any MCP client (an IDE, a desktop assistant,
another agent) can call them. Run: make mcp (stdio transport)."""
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("agentops-guard")


@mcp.tool()
def detect_incident(log_lines: list[str]) -> dict:
    """Return {is_anomaly, confidence, unusual_events, missing_events} for a window of HDFS log lines."""
    from agentops_guard.agents.detector_agent import get_detector
    d = get_detector().predict(log_lines)
    return {"is_anomaly": d.is_anomaly, "confidence": d.confidence,
            "unusual_events": d.unusual, "missing_events": d.missing}


@mcp.tool()
def search_runbook(query: str, k: int = 2) -> list[dict]:
    """Return the most relevant runbooks for a description of the symptoms."""
    from agentops_guard.rag.retriever import get_retriever
    return [{"runbook": c.source, "score": round(c.score, 3), "text": c.text} for c in get_retriever().search(query, k)]


@mcp.tool()
def handle_incident(log_lines: list[str]) -> dict:
    """Run the full supervised multi-agent pipeline (actions are simulated)."""
    from agentops_guard.agents.graph import run_incident
    return run_incident(log_lines)


if __name__ == "__main__":
    mcp.run()
