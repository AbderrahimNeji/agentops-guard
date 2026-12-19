"""Open-set guard: log lines that match no known HDFS event type.

The RandomForest only knows the 19 event types of its training sample and silently
ignores any other line, so a failure it was never trained on looks normal. This module
knows the full vocabulary of the HDFS log: the 29 event templates LogHub extracted from
all 11 million lines of HDFS_v1 (loghub_hdfs_templates.csv, from the LogHub dataset,
Zhu et al., ISSRE 2023) plus the sample's own templates. A line matching none of them is
"novel": the incident is flagged and routed to a human instead of being dropped.
"""
import csv
import re
from functools import lru_cache
from pathlib import Path

from agentops_guard.ml.features import HEADER_RE

LOGHUB_TEMPLATES = Path(__file__).with_name("loghub_hdfs_templates.csv")
MAX_REPORTED = 5


def _fragments(template: str) -> list[str]:
    """'[*]Receiving block[*]src:[*]' or 'Receiving block <*> src: /<*>' -> literal fragments."""
    return [f.strip() for f in re.split(r"\[\*\]|<\*>", template) if f.strip(" /:")]


@lru_cache(maxsize=1)
def _vocabulary(extra: tuple[str, ...] = ()) -> list[list[str]]:
    with open(LOGHUB_TEMPLATES) as f:
        temps = [row["EventTemplate"] for row in csv.DictReader(f)]
    return [_fragments(t) for t in (*temps, *extra)]


def content_of(line: str) -> str:
    m = HEADER_RE.match(line.strip())
    return m.group(1) if m else line.strip()


def is_known(content: str, vocabulary: list[list[str]]) -> bool:
    for frags in vocabulary:
        pos, ok = 0, True
        for frag in frags:
            i = content.find(frag, pos)
            if i < 0:
                ok = False
                break
            pos = i + len(frag)
        if ok:
            return True
    return False


def novel_lines(lines: list[str], sample_templates: dict[str, str] | None = None) -> list[str]:
    """Contents of the lines that match no known event type (deduplicated, at most 5)."""
    vocab = _vocabulary(tuple(sorted((sample_templates or {}).values())))
    out: list[str] = []
    for line in lines:
        if not line or not line.strip():
            continue
        c = content_of(line)
        if not is_known(c, vocab) and c not in out:
            out.append(c)
            if len(out) == MAX_REPORTED:
                break
    return out
