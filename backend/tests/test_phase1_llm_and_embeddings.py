from __future__ import annotations

import json
import logging
from types import SimpleNamespace
from fastapi.testclient import TestClient
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.embeddings import DeterministicHashEmbeddingProvider, EmbeddingProvider
from app.llm import MockLLMClient, OpenAICompatibleLLMClient
from app.main import create_app
from app.providers import create_embedding_provider, create_llm_client
from app.schemas import (
    ClassifyContext,
    ClassifyInput,
    ClassifyOutput,
    DraftLineSummary,
    OpenQuestionSummary,
    QuestionPromptSpec,
)


def test_classify_output_validation():
    out = ClassifyOutput(
        intent="new_bill",
        transcript="1 kg chana dal",
        language="hi",
        items=[
            {
                "spoken": "चना दाल",
                "transliterated": "chana dal",
                "english": "Bengal Gram",
                "qty": 1.0,
                "unit": "kg",
            }
        ],
    )
    assert out.items[0].qty == 1.0
    assert out.items[0].unit == "kg"

    with pytest.raises(ValidationError):
        ClassifyOutput(
            intent="edit",
            edits=[{"line_id": "L1", "op": "set_qty", "value": -2}],
        )


def test_mock_llm_parses_new_bill_answers_and_edits():
    llm = MockLLMClient()

    res1 = llm.classify(ClassifyInput(text="1 kg chana dal aur aadha kilo cheeni"))
    assert res1.intent == "new_bill"
    assert len(res1.items) == 2
    assert res1.items[0].qty == 1.0
    assert res1.items[0].unit == "kg"
    assert res1.items[0].transliterated == "chana dal"
    assert res1.items[1].qty == 0.5
    assert res1.items[1].unit == "kg"
    assert res1.items[1].transliterated == "cheeni"

    ctx_q = ClassifyContext(
        phase="awaiting_answer",
        open_questions=[
            OpenQuestionSummary(line_id="L1", kind="price", prompt="Rate?")
        ],
    )
    res2 = llm.classify(ClassifyInput(text="100 rupees", context=ctx_q))
    assert res2.intent == "answer"
    assert res2.answers[0].line_id == "L1"
    assert res2.answers[0].price == 100.0

    ctx_draft = ClassifyContext(
        phase="ready",
        draft_lines=[
            DraftLineSummary(
                line_id="L1",
                spoken="chana dal",
                transliterated="chana dal",
                qty=1.0,
                unit="kg",
                unit_price=100.0,
                status="resolved",
            )
        ],
    )
    res3 = llm.classify(ClassifyInput(text="change qty to 2", context=ctx_draft))
    assert res3.intent == "edit"
    assert res3.edits[0].op == "set_qty"
    assert res3.edits[0].value == 2.0

    q_text = llm.phrase_questions(
        [QuestionPromptSpec(line_id="L1", kind="price", spoken="chana dal", qty=1, unit="kg")],
        language="hi",
    )
    assert "chana dal" in q_text
    assert "1 kg" in q_text


def test_openai_compatible_client_payload_and_json_parse(monkeypatch):
    captured: dict = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            payload = {
                "intent": "new_bill",
                "transcript": "1 kg chana dal",
                "language": "hi",
                "items": [
                    {
                        "spoken": "चना दाल",
                        "transliterated": "chana dal",
                        "english": None,
                        "qty": 1,
                        "unit": "kg",
                        "inline_price": None,
                        "inline_price_basis": "unclear",
                    }
                ],
                "answers": [],
                "choices": [],
                "edits": [],
                "manage_request": None,
            }
            msg = SimpleNamespace(content=json.dumps(payload))
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    client = OpenAICompatibleLLMClient(
        api_key="test-key",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        model="gemini-2.5-flash",
    )
    monkeypatch.setattr(client._client.chat, "completions", FakeCompletions())

    out = client.classify(
        ClassifyInput(audio_bytes=b"RIFFfakewav", audio_format="wav")
    )
    assert out.intent == "new_bill"
    assert out.items[0].spoken == "चना दाल"
    user_msg = captured["messages"][1]["content"]
    assert isinstance(user_msg, list)
    assert user_msg[1]["type"] == "input_audio"
    assert user_msg[1]["input_audio"]["format"] == "wav"


def test_deterministic_embedding_provider_similarity():
    emb = DeterministicHashEmbeddingProvider()
    vecs = emb.embed_texts(["chana dal", "chana daal", "surf excel"])
    assert len(vecs) == 3
    sim_close = EmbeddingProvider.cosine_similarity(vecs[0], vecs[1])
    sim_far = EmbeddingProvider.cosine_similarity(vecs[0], vecs[2])
    assert sim_close > sim_far


def test_provider_factories_default_to_mock(caplog):
    cfg = Settings(llm_provider="mock", embedding_provider="mock")
    with caplog.at_level(logging.ERROR):
        assert isinstance(create_llm_client(cfg), MockLLMClient)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any("LLM_API_KEY" in r.message for r in errors)
    assert isinstance(create_embedding_provider(cfg), DeterministicHashEmbeddingProvider)


@pytest.mark.parametrize("provider", ["mock", "openai"])
@pytest.mark.parametrize("api_key", ["", "   "])
def test_create_llm_client_logs_error_when_api_key_missing(caplog, provider, api_key):
    cfg = Settings(llm_provider=provider, llm_api_key=api_key)
    with caplog.at_level(logging.ERROR):
        client = create_llm_client(cfg)
    assert isinstance(client, MockLLMClient)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "LLM_API_KEY" in errors[0].message


def test_app_startup_logs_error_when_api_key_missing(caplog):
    cfg = Settings(
        database_path=":memory:",
        jwt_secret="test-secret-key-at-least-32-chars-long",
        llm_provider="mock",
        llm_api_key="",
    )
    with caplog.at_level(logging.ERROR):
        with TestClient(create_app(cfg)):
            pass
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any("LLM_API_KEY" in r.message for r in errors)
