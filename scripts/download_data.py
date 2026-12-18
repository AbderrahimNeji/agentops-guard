"""Download a labelled HDFS log sample from LogHub (via the loglizer repo).

Files (check the URLs still work before Day 1):
- HDFS_100k.log_structured.csv : 100k log lines already parsed into templates (EventId)
- anomaly_label.csv            : BlockId -> Normal / Anomaly
"""
from pathlib import Path
import requests

BASE = "https://raw.githubusercontent.com/logpai/loglizer/master/data/HDFS/"
FILES = ["HDFS_100k.log_structured.csv", "anomaly_label.csv"]
OUT = Path("data/raw")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = OUT / name
        if dest.exists():
            print(f"skip {name} (already there)")
            continue
        print(f"downloading {name} ...")
        r = requests.get(BASE + name, timeout=120)
        r.raise_for_status()
        dest.write_bytes(r.content)
        print(f"  -> {dest} ({len(r.content) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
