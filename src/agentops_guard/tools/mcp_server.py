"""BONUS (Day 2 if time left): expose the tools through MCP so any MCP client
(Claude Desktop, an IDE, another agent) can call them.

Docs: https://modelcontextprotocol.io  (python SDK: `mcp`, FastMCP)
"""
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("agentops-guard")


@mcp.tool()
def detect_incident(log_lines: list[str]) -> dict:
    """Return {is_anomaly, confidence} for a window of HDFS log lines."""
    # TODO: call agentops_guard.ml.detector.Detector().predict(log_lines)
    raise NotImplementedError


@mcp.tool()
def search_runbook(query: str) -> list[str]:
    """Return the most relevant runbook passages."""
    # TODO: call RunbookRetriever
    raise NotImplementedError


if __name__ == "__main__":
    mcp.run()
