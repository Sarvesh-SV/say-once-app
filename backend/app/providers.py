from __future__ import annotations

import logging

from app.config import Settings, get_settings
from app.embeddings import (
    BgeM3EmbeddingProvider,
    DeterministicHashEmbeddingProvider,
    EmbeddingProvider,
)
from app.llm import LLMClient, MockLLMClient, OpenAICompatibleLLMClient

logger = logging.getLogger(__name__)


def create_llm_client(settings: Settings | None = None) -> LLMClient:
    cfg = settings or get_settings()
    api_key = cfg.llm_api_key.strip()
    if not api_key:
        logger.error(
            "LLM_API_KEY is not provided (LLM_PROVIDER=%r); falling back to MockLLMClient.",
            cfg.llm_provider,
        )
        return MockLLMClient()

    if cfg.llm_provider == "openai":
        return OpenAICompatibleLLMClient(
            api_key=api_key,
            base_url=cfg.llm_base_url,
            model=cfg.llm_model,
            timeout=cfg.llm_timeout_seconds,
        )

    if cfg.llm_provider != "mock":
        logger.error(
            "Unsupported LLM_PROVIDER=%r; falling back to MockLLMClient.",
            cfg.llm_provider,
        )
    return MockLLMClient()


def create_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.embedding_provider == "bge-m3":
        return BgeM3EmbeddingProvider(model_name=cfg.embedding_model)
    return DeterministicHashEmbeddingProvider()
