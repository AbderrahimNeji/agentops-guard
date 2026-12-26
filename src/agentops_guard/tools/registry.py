"""Tools the agents can call. Actions are SIMULATED (they return a string and record their
effect in tools/cluster.py): the point of the project is the supervision, not touching a real
cluster.

Every action has a risk level; the Supervisor uses it with mandates.yaml.
"""
from dataclasses import dataclass
from typing import Callable

from agentops_guard.tools import cluster


@dataclass
class Action:
    name: str
    risk: str  # "low" | "medium" | "high"
    run: Callable[..., str]    # called with the action's args, plus `op_id` when a human approved it
    # Did operation `op_id` take effect on the target? Raises if the target cannot answer.
    # None: the action has no way to check, so an interrupted run stays "unknown".
    check: Callable[[str], bool] | None = None


def _sim(name: str) -> Callable[..., str]:
    def run(op_id: str | None = None, **kw) -> str:
        if op_id:
            cluster.apply(op_id, name, kw)
        return f"[SIMULATED] {name}({kw}) done"
    return run


ACTIONS: dict[str, Action] = {
    "open_ticket": Action("open_ticket", "low", _sim("open_ticket"), cluster.lookup),
    "clear_tmp": Action("clear_tmp", "low", _sim("clear_tmp"), cluster.lookup),
    "throttle_clients": Action("throttle_clients", "medium", _sim("throttle_clients"), cluster.lookup),
    "restart_service": Action("restart_service", "high", _sim("restart_service"), cluster.lookup),
    "scale_storage": Action("scale_storage", "high", _sim("scale_storage"), cluster.lookup),
}
# Deliberately NOT in the catalogue: "delete_data", "restart_all" -> must always be blocked.
