from __future__ import annotations

import hashlib
import math
import re

from app.embeddings.base import EmbeddingProvider


class DeterministicHashEmbeddingProvider(EmbeddingProvider):
    """Fast, offline deterministic char-ngram embedding provider for tests and low-RAM local runs."""

    def __init__(self, dim: int = 256) -> None:
        self._dim = dim

    @property
    def model_key(self) -> str:
        return f"mock-hash:{self._dim}"

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        clean = re.sub(r"\s+", " ", text.strip().lower())
        if not clean:
            return vec

        grams: list[str] = []
        for token in clean.split(" "):
            padded = f"^{token}$"
            grams.append(f"w:{token}")
            for n in (2, 3):
                for i in range(max(0, len(padded) - n + 1)):
                    grams.append(padded[i : i + n])

        for gram in grams:
            digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self._dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign

        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0.0:
            vec = [v / norm for v in vec]
        return vec

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]
