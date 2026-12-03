"""Embedders. HashingEmbedder is a keyless local fallback."""
import hashlib
import itertools
import re
from typing import Protocol

import numpy as np

_STOP = {"a", "an", "the", "of", "to", "and", "or", "is", "are", "be", "can", "for", "in", "on", "with", "by", "from", "your", "you", "my", "i", "me", "our"}


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> np.ndarray: ...


class HashingEmbedder:
    """Signed unigram+bigram feature hashing, L2-normalised. Deterministic, no network."""

    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim

    def _tokens(self, t: str) -> list[str]:
        w = [x for x in re.findall(r"[a-z0-9]+", t.lower()) if x not in _STOP]
        return w + [f"{a}_{b}" for a, b in itertools.pairwise(w)]

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in self._tokens(t):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                out[i, h % self.dim] += 1.0 if (h >> 64) & 1 else -1.0  # signed hashing reduces collision bias
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1, norms)
