from __future__ import annotations

from typing import Any

from app.embeddings.base import EmbeddingProvider


class BgeM3EmbeddingProvider(EmbeddingProvider):
    """Production multilingual embedding provider using BAAI/bge-m3 via sentence-transformers."""

    def __init__(self, model_name: str = "BAAI/bge-m3", device: str | None = None) -> None:
        self._model_name = model_name
        self._device = device
        self._model: Any = None

    @property
    def model_key(self) -> str:
        return f"bge-m3:{self._model_name}"

    def _ensure_model(self) -> Any:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise RuntimeError(
                    "sentence-transformers is required for EMBEDDING_PROVIDER=bge-m3. "
                    "Install it with: pip install sentence-transformers"
                ) from exc
            kwargs: dict[str, Any] = {}
            if self._device:
                kwargs["device"] = self._device
            self._model = SentenceTransformer(self._model_name, **kwargs)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._ensure_model()
        vectors = model.encode(texts, normalize_embeddings=True)
        return [vec.tolist() for vec in vectors]
