import sys
from pathlib import Path

# eval/ scripts are imported by tests as the `eval` package (repo root on the path)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
