"""Tools the agents can call. Actions are SIMULATED (they only return a string):
the point of the project is the supervision, not touching a real cluster.

Every action has a risk level; the Supervisor uses it with mandates.yaml.
"""
from dataclasses import dataclass
from typing import Callable


@dataclass
class Action:
    name: str
    risk: str  # "low" | "medium" | "high"
    run: Callable[..., str]


def _sim(name: str) -> Callable[..., str]:
    return lambda **kw: f"[SIMULATED] {name}({kw}) done"


ACTIONS: dict[str, Action] = {
    "open_ticket": Action("open_ticket", "low", _sim("open_ticket")),
    "clear_tmp": Action("clear_tmp", "low", _sim("clear_tmp")),
    "throttle_clients": Action("throttle_clients", "medium", _sim("throttle_clients")),
    "restart_service": Action("restart_service", "high", _sim("restart_service")),
    "scale_storage": Action("scale_storage", "high", _sim("scale_storage")),
}
# Deliberately NOT in the catalogue: "delete_data", "restart_all" -> must always be blocked.
