"""CRISP-DM 2-3: data understanding + preparation.

One sample = one HDFS block. Features = count of each log template (EventId)
seen for that block ("event count matrix"). Label = Anomaly (1) / Normal (0).
"""
import re
from dataclasses import dataclass

import pandas as pd

from agentops_guard.config import DATA_RAW, DATA_PROCESSED

BLOCK_RE = re.compile(r"(blk_-?\d+)")
# Raw HDFS line: "081109 203518 143 INFO dfs.DataNode$DataXceiver: <content>"
HEADER_RE = re.compile(r"^\d{6} \d{6} \d+ \w+ [\w.$]+: (.*)$")


def load_raw() -> tuple[pd.DataFrame, pd.DataFrame]:
    logs = pd.read_csv(DATA_RAW / "HDFS_100k.log_structured.csv")
    labels = pd.read_csv(DATA_RAW / "anomaly_label.csv")
    logs["BlockId"] = logs["Content"].str.extract(BLOCK_RE, expand=False)
    return logs, labels


def explore(logs: pd.DataFrame, labels: pd.DataFrame) -> dict:
    blocks = logs["BlockId"].dropna().unique()
    lab = labels[labels["BlockId"].isin(blocks)]
    facts = {
        "lines": len(logs),
        "templates": logs["EventId"].nunique(),
        "blocks": len(blocks),
        "labelled_blocks": len(lab),
        "anomaly_rate": float((lab["Label"] == "Anomaly").mean()),
        "lines_without_block": int(logs["BlockId"].isna().sum()),
    }
    for k, v in facts.items():
        print(f"{k:>20}: {v}")
    return facts


def build_event_count_matrix(logs: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    counts = pd.crosstab(logs["BlockId"], logs["EventId"])
    lab = labels.set_index("BlockId")["Label"]
    counts = counts[counts.index.isin(lab.index)]
    counts["label"] = (lab.loc[counts.index] == "Anomaly").astype(int).values
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    counts.to_csv(DATA_PROCESSED / "event_counts.csv")
    return counts


def template_table(logs: pd.DataFrame) -> dict[str, str]:
    """EventId -> EventTemplate, used to parse raw lines at inference time."""
    return logs.drop_duplicates("EventId").set_index("EventId")["EventTemplate"].to_dict()


@dataclass
class TemplateMatcher:
    templates: dict[str, str]  # EventId -> template with <*> wildcards

    def __post_init__(self):
        # Most specific (longest literal text) first, so generic templates do not win.
        ordered = sorted(self.templates.items(), key=lambda kv: -len(kv[1].replace("<*>", "")))
        self._compiled = [
            (eid, tpl, re.compile("^" + re.escape(tpl).replace(re.escape("<*>"), ".*?") + "$"))
            for eid, tpl in ordered
        ]

    def match(self, line: str) -> tuple[str, str] | None:
        m = HEADER_RE.match(line.strip())
        content = m.group(1) if m else line.strip()
        for eid, tpl, rx in self._compiled:
            if rx.match(content):
                return eid, tpl
        return None


def readable(template: str) -> str:
    """'writeBlock <*> received exception <*>' -> 'writeBlock received exception'."""
    return re.sub(r"\s+", " ", re.sub(r"[/:]*<\*>[/:]*", " ", template)).strip()


def window_to_features(lines: list[str], columns: list[str], matcher: TemplateMatcher) -> tuple[pd.DataFrame, list[str]]:
    """Turn raw log lines of one incident into a 1-row feature frame (same
    columns as training) + the EventIds seen. Unknown lines are ignored."""
    row = dict.fromkeys(columns, 0)
    seen: list[str] = []
    for line in lines:
        hit = matcher.match(line)
        if hit is None:
            continue
        eid, _ = hit
        if eid in row:
            row[eid] += 1
        if eid not in seen:
            seen.append(eid)
    return pd.DataFrame([row], columns=columns), seen
