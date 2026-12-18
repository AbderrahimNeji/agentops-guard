"""CRISP-DM 2-3: data understanding + preparation.

One sample = one HDFS block. Features = count of each log template (EventId)
seen for that block ("event count matrix"). Label = Anomaly (1) / Normal (0).
"""
import re
import pandas as pd

from agentops_guard.config import DATA_RAW, DATA_PROCESSED

BLOCK_RE = re.compile(r"(blk_-?\d+)")


def load_raw() -> tuple[pd.DataFrame, pd.DataFrame]:
    logs = pd.read_csv(DATA_RAW / "HDFS_100k.log_structured.csv")
    labels = pd.read_csv(DATA_RAW / "anomaly_label.csv")
    return logs, labels


def explore(logs: pd.DataFrame, labels: pd.DataFrame) -> None:
    """TODO (Day 1, morning): print the facts you will put in the README.
    - number of lines, of distinct EventIds, of blocks
    - class balance (anomaly rate): it is imbalanced -> choose F1/recall, not accuracy
    """
    raise NotImplementedError


def build_event_count_matrix(logs: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """TODO: return one row per BlockId, one column per EventId, + 'label' column.
    Hint: logs['BlockId'] = logs['Content'].str.extract(BLOCK_RE)
          pd.crosstab(logs['BlockId'], logs['EventId'])
    Keep only blocks present in labels. Save to DATA_PROCESSED / 'event_counts.csv'.
    """
    raise NotImplementedError


def window_to_features(lines: list[str], columns: list[str]) -> pd.DataFrame:
    """Used at inference time by the Detector agent: turn raw log lines of one
    incident into a 1-row DataFrame with the same columns as training.
    TODO: map each line to its EventId (simplest: reuse the template table from
    the structured CSV, or match on a regex per template)."""
    raise NotImplementedError
