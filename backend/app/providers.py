from __future__ import annotations

from app.config import Settings, get_settings
from app.embeddings import (
    BgeM3EmbeddingProvider,
    DeterministicHashEmbeddingProvider,
    EmbeddingProvider,
)
from app.llm import LLMClient, MockLLMClient, OpenAICompatibleLLMClient


def create_llm_client(settings: Settings | None = None) -> LLMClient:
    cfg = settings or get_settings()
    if cfg.llm_provider == "openai" and cfg.llm_api_key:
        return OpenAICompatibleLLMClient(
            api_key=cfg.llm_api_key,
            base_url=cfg.llm_base_url,
            model=cfg.llm_model,
            timeout=cfg.llm_timeout_seconds,
        )
    return MockLLMClient()


def create_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.embedding_provider == "bge-m3":
        return BgeM3EmbeddingProvider(model_name=cfg.embedding_model)
    return DeterministicHashEmbeddingProvider()
