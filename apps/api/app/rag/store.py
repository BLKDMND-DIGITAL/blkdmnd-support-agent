"""Vector store protocol + in-memory implementation."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from .chunker import Chunk, chunk_markdown
from .embed import Embedder


@dataclass
class Hit:
    chunk: Chunk
    score: float


class VectorStore(Protocol):
    def search(self, query: str, k: int = 3, tier: str | None = None) -> list[Hit]: ...


class InMemoryVectorStore:
    def __init__(self, embedder: Embedder) -> None:
        self.embedder = embedder
        self.chunks: list[Chunk] = []
        self.matrix = np.zeros((0, embedder.dim), dtype=np.float32)

    def add(self, chunks: list[Chunk]) -> None:
        self.chunks.extend(chunks)
        self.matrix = np.vstack([self.matrix, self.embedder.embed([c.text for c in chunks])])

    def search(self, query: str, k: int = 3, tier: str | None = None) -> list[Hit]:
        if not self.chunks:
            return []
        q = self.embedder.embed([query])[0]
        scores = self.matrix @ q
        order = np.argsort(-scores)
        hits = [Hit(self.chunks[i], float(scores[i])) for i in order
                if tier is None or tier in self.chunks[i].tiers]
        return hits[:k]


def load_policies(store: InMemoryVectorStore, folder: Path) -> int:
    n = 0
    for p in sorted(folder.glob("*.md")):
        chunks = chunk_markdown(p.stem, p.read_text())
        store.add(chunks)
        n += len(chunks)
    return n
