from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Sequence

from app.schemas import ClassifyInput, ClassifyOutput, QuestionPromptSpec

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel


class LLMClient(ABC):
    """Abstract interface for the Multimodal classifier, question phraser, and Manage chat model."""

    @abstractmethod
    def classify(self, inp: ClassifyInput) -> ClassifyOutput:
        """Single multimodal call returning structured intent, transcript, and extracted actions."""

    @abstractmethod
    def phrase_questions(self, specs: list[QuestionPromptSpec], language: str) -> str:
        """Phrase batched unresolved-line questions in the shopkeeper's native language."""

    def get_langchain_model(self) -> BaseChatModel | None:
        """Optional LangChain BaseChatModel for the Manage ReAct agent."""
        return None

    def run_react_agent(
        self,
        *,
        system_prompt: str,
        user_message: str,
        tools: Sequence[Any],
        max_steps: int = 8,
    ) -> str | None:
        """Optional ReAct tool-calling runner preserving provider tool-call metadata (e.g. Gemini thought_signature)."""
        return None
