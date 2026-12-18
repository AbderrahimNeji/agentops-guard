"""Small RAG over runbooks/*.md: one chunk per runbook, local MiniLM embeddings,
cosine similarity (same approach as the IT Strategix assistant)."""
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from agentops_guard.config import RUNBOOKS

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
DENSE_WEIGHT = 0.5  # hybrid score = 0.5 * cosine + 0.5 * lexical overlap
STOP = {"the", "a", "of", "to", "for", "and", "or", "no", "on", "in", "from", "events", "event", "unusual", "missing", "expected", "block"}


def tokens(text: str) -> set[str]:
    """Lowercase word tokens; camelCase is split (writeBlock -> write, block)."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return {t for t in re.findall(r"[a-z]+", text.lower()) if t not in STOP and len(t) > 2}


@dataclass
class Chunk:
    source: str  # runbook file stem, e.g. "disk_full"
    text: str
    score: float = 0.0


@lru_cache(maxsize=1)
def _encoder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME)


class RunbookRetriever:
    def __init__(self, folder=RUNBOOKS):
        self.folder = folder
        self.chunks: list[Chunk] = []
        self.matrix: np.ndarray | None = None
        self.keys: list[set[str]] = []

    @staticmethod
    def _key(text: str) -> str:
        """What we embed: the title + the Symptoms line. Embedding the whole
        runbook diluted the signal (causes/remediation text matched everything)."""
        lines = text.splitlines()
        title = lines[0].lstrip("# ") if lines else ""
        symptoms = next((l for l in lines if l.startswith("Symptoms")), "")
        return f"{title}. {symptoms}"

    def index(self) -> "RunbookRetriever":
        self.chunks = [Chunk(p.stem, p.read_text()) for p in sorted(self.folder.glob("*.md"))]
        keys = [self._key(c.text) for c in self.chunks]
        self.matrix = _encoder().encode(keys, normalize_embeddings=True)
        self.keys = [tokens(k) for k in keys]
        return self

    def search(self, query: str, k: int = 2) -> list[Chunk]:
        if self.matrix is None:
            self.index()
        q = _encoder().encode([query], normalize_embeddings=True)[0]
        qt = tokens(query)
        lexical = np.array([len(qt & k) / max(len(qt), 1) for k in self.keys])
        scores = DENSE_WEIGHT * (self.matrix @ q) + (1 - DENSE_WEIGHT) * lexical
        top = np.argsort(-scores)[:k]
        return [Chunk(self.chunks[i].source, self.chunks[i].text, float(scores[i])) for i in top]


@lru_cache(maxsize=1)
def get_retriever() -> RunbookRetriever:
    return RunbookRetriever().index()
