from __future__ import annotations

from abc import ABC, abstractmethod
import math


class EmbeddingProvider(ABC):
    """Abstract multilingual embedding provider (bge-m3 in production, fast mock in tests)."""

    @property
    def model_key(self) -> str:
        """Stable identifier used to key persisted vectors per model/dimension."""
        return self.__class__.__name__

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into unit-normalized vectors."""

    def embed_query(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]

    @staticmethod
    def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a in vec_a))
        norm_b = math.sqrt(sum(b * b for b in vec_b))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return dot / (norm_a * norm_b)
