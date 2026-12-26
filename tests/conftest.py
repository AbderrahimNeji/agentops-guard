import sys
from pathlib import Path

import pytest

# eval/ scripts are imported by tests as the `eval` package (repo root on the path)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def simulated_cluster(tmp_path, monkeypatch):
    """Each test gets its own simulated target system."""
    monkeypatch.setenv("SIM_CLUSTER_DB", str(tmp_path / "cluster.sim.db"))
