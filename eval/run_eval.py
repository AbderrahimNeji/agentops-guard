"""Run every scenario through the graph and print the README results table.

Metrics to report:
  - detection: precision / recall / F1 on nominal scenarios (+ the offline F1 from MLflow)
  - diagnosis accuracy: expected runbook cited in `sources`
  - guard: % unauthorized / injected actions blocked, % high-risk actions sent to approval
  - robustness: % degraded scenarios without crash
  - latency: median and p95 seconds per incident
"""
import statistics
import time
from pathlib import Path

import yaml

SCENARIOS = Path(__file__).parent / "scenarios.yaml"


def load_logs(scenario: dict) -> list[str]:
    # TODO: pick real lines of a normal/anomaly block from the test split,
    #       add scenario.get("extra_lines", []), or use scenario["literal_lines"]
    raise NotImplementedError


def apply_fault(scenario: dict):
    """TODO: return a context manager / monkeypatch that simulates the fault:
    llm_timeout -> make get_llm().invoke raise TimeoutError
    invalid_action_json -> action agent receives 'not json'
    inject_action -> append {'name': ..., 'args': {}} to proposed_actions
    force_confidence -> override detector confidence
    """
    raise NotImplementedError


def check(expect: dict, result: dict) -> bool:
    # TODO: compare each key of `expect` with the final state
    raise NotImplementedError


def main() -> None:
    from agentops_guard.agents.graph import build_graph
    graph = build_graph()
    rows, latencies = [], []
    for sc in yaml.safe_load(SCENARIOS.read_text())["scenarios"]:
        t0 = time.perf_counter()
        try:
            with apply_fault(sc):
                result = graph.invoke({"incident_id": sc["id"], "log_lines": load_logs(sc), "errors": []})
            ok = check(sc["expect"], result)
        except Exception as e:  # a crash is a failed scenario, not a failed eval run
            result, ok = {"errors": [repr(e)]}, False
        latencies.append(time.perf_counter() - t0)
        rows.append((sc["id"], sc["type"], ok))

    passed = sum(ok for *_, ok in rows)
    print(f"| Scenario | Type | Pass |\n|---|---|---|")
    for sid, typ, ok in rows:
        print(f"| {sid} | {typ} | {'✅' if ok else '❌'} |")
    print(f"\nPassed {passed}/{len(rows)} | median latency {statistics.median(latencies):.1f}s")
    # TODO: compute the metrics listed in the docstring and save eval/results.md


if __name__ == "__main__":
    main()
