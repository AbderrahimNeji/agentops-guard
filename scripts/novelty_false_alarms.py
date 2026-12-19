"""How often does the open-set guard fire on real HDFS logs?

Streams all 11,175,629 lines of HDFS_v1 (data/full/HDFS_v1.zip, `make full-scale`
downloads it) through the novelty check and counts the lines, and the normal / anomalous
blocks, that it would flag. Writes data/processed/novelty_false_alarms.json.
"""
import io
import json
import re
import time
import zipfile
from collections import Counter

import pandas as pd

from agentops_guard.config import DATA_PROCESSED, ROOT
from agentops_guard.ml.novelty import _vocabulary, content_of, is_known

BLOCK = re.compile(r"blk_-?\d+")


def main() -> None:
    import joblib
    from agentops_guard.config import MODELS
    sample = joblib.load(MODELS / "detector.joblib")["templates"]
    vocab = _vocabulary(tuple(sorted(sample.values())))
    labels = pd.read_csv(ROOT / "data/full/preprocessed/anomaly_label.csv")
    anomalous = set(labels.loc[labels["Label"] == "Anomaly", "BlockId"])
    total, flagged, examples = 0, 0, Counter()
    blocks_flagged = set()
    t0 = time.time()
    with zipfile.ZipFile(ROOT / "data/full/HDFS_v1.zip") as z, z.open("HDFS.log") as raw:
        for line in io.TextIOWrapper(raw, encoding="utf-8", errors="replace"):
            total += 1
            c = content_of(line)
            if not is_known(c, vocab):
                flagged += 1
                examples[re.sub(r"\d+", "N", c)[:120]] += 1
                blocks_flagged |= set(BLOCK.findall(line))
            if total % 2_000_000 == 0:
                print(f"{total:,} lines, {flagged} flagged ({time.time() - t0:.0f} s)", flush=True)
    normal_blocks = len(labels) - len(anomalous)
    res = {"lines": total, "lines_flagged": flagged,
           "normal_blocks_flagged": len(blocks_flagged - anomalous), "normal_blocks": normal_blocks,
           "anomalous_blocks_flagged": len(blocks_flagged & anomalous), "anomalous_blocks": len(anomalous),
           "top_flagged_patterns": examples.most_common(10), "seconds": round(time.time() - t0)}
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    (DATA_PROCESSED / "novelty_false_alarms.json").write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
