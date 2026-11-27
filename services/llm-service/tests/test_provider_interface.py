"""Pruebas unitarias para la interfaz común LlmProvider y la selección por configuración."""

import asyncio

import pytest
from catalog_client import CatalogClient
from chat_orchestrator import ChatOrchestrator
from consumer import LlmConsumer
from flix_common.contracts.chat import ChatMessage, ChatRequest, ChatRole
from flix_common.contracts.llm import (
    ImputedRating,
    LlmBatchError,
    LlmImputationResponsePayload,
    ReviewForImputation,
)
from flix_common.contracts.translation import SupportedLanguage, TranslateItem, TranslateRequest
from ollama_provider import OllamaProvider
from provider import GeminiProvider, LlmProvider, build_provider
from translator import Translator


class FakeLlmProvider:
    """Proveedor falso en memoria para validar el desacoplamiento respecto a Gemini."""

    provider_name = "fake"

    def __init__(self, model: str = "fake-model-v1") -> None:
        self.model = model
        self.calls: list[str] = []

    async def generate_ratings(
        self,
        reviews: list[ReviewForImputation],
        batch_id: str,
    ) -> tuple[LlmImputationResponsePayload | None, LlmBatchError | None]:
        self.calls.append(f"ratings:{batch_id}")
        results = [
            ImputedRating(
                review_id=rev.review_id,
                rating=4,
                justification="Justificación generada por proveedor falso",
            )
            for rev in reviews
        ]
        return LlmImputationResponsePayload(batch_id=batch_id, results=results, failed=[]), None

    async def complete(
        self,
        user_prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
        response_mime_type: str | None = "application/json",
    ) -> tuple[str | None, LlmBatchError | None]:
        self.calls.append("complete")
        if "planificador" in (system_instruction or "").lower() or "intent" in user_prompt.lower():
            return '{"intent": "other", "reply_hint": "solo cine"}', None
        return '{"translations": [{"id": "m1", "text": "Hola mundo"}]}', None


def test_fake_provider_implements_llm_provider_protocol() -> None:
    fake = FakeLlmProvider()
    assert isinstance(fake, LlmProvider)


def test_build_provider_gemini_and_unsupported() -> None:
    provider = build_provider(provider_name="gemini", api_key="test-key", model="gemini-2.5-flash")
    assert isinstance(provider, GeminiProvider)
    assert isinstance(provider, LlmProvider)
    assert provider.provider_name == "gemini"
    assert provider.model == "gemini-2.5-flash"

    with pytest.raises(ValueError, match="no soportado"):
        build_provider(provider_name="desconocido")


def test_consumer_and_translator_work_with_fake_provider() -> None:
    fake = FakeLlmProvider()
    consumer = LlmConsumer(connection_url="amqp://guest:guest@localhost:5672/", provider=fake)
    assert consumer.provider is fake

    translator = Translator(provider=fake)
    req = TranslateRequest(
        target_lang=SupportedLanguage("es"),
        items=[TranslateItem(id="m1", text="Hello world")],
    )
    resp = asyncio.run(translator.translate(req))
    assert resp.items[0].status == "ok"
    assert resp.items[0].text == "Hola mundo"
    assert "complete" in fake.calls


def test_chat_orchestrator_works_with_fake_provider() -> None:
    fake = FakeLlmProvider()
    orchestrator = ChatOrchestrator(provider=fake, catalog_client=CatalogClient())
    req = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="¿Cuál es el clima?")])
    resp = asyncio.run(orchestrator.handle_chat(req))
    assert resp.picks == []
    assert "complete" in fake.calls


def test_auto_provider_selection_without_and_with_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)

    default_prov = build_provider()
    assert isinstance(default_prov, OllamaProvider)
    assert default_prov.provider_name == "ollama"
    assert default_prov.model == "qwen2.5:1.5b"

    gemini_prov = build_provider(api_key="test-key")
    assert isinstance(gemini_prov, GeminiProvider)
    assert gemini_prov.provider_name == "gemini"
    assert gemini_prov.model == "gemini-2.5-flash"
