"""Small RAG over runbooks/*.md (same approach as your IT Strategix project:
split, local MiniLM embeddings, cosine similarity)."""
from dataclasses import dataclass
import numpy as np

from agentops_guard.config import RUNBOOKS


@dataclass
class Chunk:
    source: str
    text: str


class RunbookRetriever:
    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        from sentence_transformers import SentenceTransformer
        self.encoder = SentenceTransformer(model_name)
        self.chunks: list[Chunk] = []
        self.matrix: np.ndarray | None = None

    def index(self) -> None:
        """TODO: read every runbooks/*.md, split (one chunk per file is fine at
        first), encode with normalize_embeddings=True, store in self.matrix."""
        raise NotImplementedError

    def search(self, query: str, k: int = 2) -> list[Chunk]:
        """TODO: encode query, cosine = matrix @ q, return top-k chunks."""
        raise NotImplementedError
