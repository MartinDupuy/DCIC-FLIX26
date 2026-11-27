"""Pruebas unitarias para el endpoint y servicio de traducción (E6a)."""

import asyncio
from unittest.mock import AsyncMock

import main
import pytest
from auth import clear_token_cache, require_llm_token
from cache import TranslationCache
from fastapi import HTTPException
from flix_common.contracts.llm import LlmBatchError
from flix_common.contracts.translation import (
    SupportedLanguage,
    TranslateItem,
    TranslateRequest,
)
from main import app, translate
from provider import GeminiProvider
from translation_prompt import check_protected_terms, normalize_text_for_comparison
from translator import Translator

TEST_TOKEN = "test_llm_secret_token_123"


@pytest.fixture(autouse=True)
def setup_auth_token(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_SERVICE_TOKEN", TEST_TOKEN)
    clear_token_cache()


def test_normalize_and_check_protected_terms():
    assert normalize_text_for_comparison("Christopher   Nolan") == "christopher nolan"
    assert normalize_text_for_comparison("Caffè") == "caffè"

    orig = "Directed by Christopher Nolan with Leonardo DiCaprio."
    trans = "Dirigida por Christopher Nolan con Leonardo DiCaprio."
    missing = check_protected_terms(
        orig, trans, ["Christopher Nolan", "Leonardo DiCaprio", "Tom Hardy"]
    )
    assert missing == []

    trans_bad = "Dirigida por Cristóbal Nolan con Leonardo."
    missing_bad = check_protected_terms(
        orig, trans_bad, ["Christopher Nolan", "Leonardo DiCaprio"]
    )
    assert "Christopher Nolan" in missing_bad
    assert "Leonardo DiCaprio" in missing_bad


def test_translation_cache():
    cache = TranslationCache(capacity=2)
    k1 = TranslationCache.compute_key("es", "Hello")
    k2 = TranslationCache.compute_key("es", "World")
    k3 = TranslationCache.compute_key("es", "Film")

    cache.set(k1, "Hola")
    cache.set(k2, "Mundo")
    # Al acceder a k1, k1 pasa a ser el más reciente y k2 pasa a ser el más antiguo
    assert cache.get(k1) == "Hola"

    # Insertar k3 desaloja k2 (LRU)
    cache.set(k3, "Película")
    assert cache.get(k3) == "Película"
    assert cache.get(k1) == "Hola"
    assert cache.get(k2) is None


def test_batching_logic():
    provider = GeminiProvider(api_key="dummy")
    translator = Translator(provider=provider)

    items = [TranslateItem(id=f"id_{i}", text=f"Text {i}") for i in range(15)]
    batches = translator._create_batches(items)
    assert len(batches) == 2
    assert len(batches[0]) == 12
    assert len(batches[1]) == 3

    big_items = [TranslateItem(id=f"big_{i}", text="x" * 3500) for i in range(3)]
    big_batches = translator._create_batches(big_items)
    assert len(big_batches) == 3


def test_auth_validation():
    clear_token_cache()
    with pytest.raises(HTTPException) as exc1:
        require_llm_token(None)
    assert exc1.value.status_code == 401

    with pytest.raises(HTTPException) as exc2:
        require_llm_token("Bearer invalid_token")
    assert exc2.value.status_code == 401

    caller = require_llm_token(f"Bearer {TEST_TOKEN}")
    assert caller == "api-gateway"


def test_endpoint_missing_api_key(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setattr(main, "LLM_API_KEY", "")

    req = TranslateRequest(
        target_lang=SupportedLanguage.SPANISH,
        items=[TranslateItem(id="1", text="Hi")],
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(translate(req, caller="api-gateway"))

    assert exc.value.status_code == 503
    assert exc.value.detail["error"] == "llm_not_configured"


def test_endpoint_successful_translation_with_cache(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main, "LLM_API_KEY", "valid_dummy_key")

    mock_provider = GeminiProvider(api_key="valid_dummy_key")
    json_response = (
        '{"translations": [{"id": "item-1", "text": "Hola mundo"}, '
        '{"id": "item-2", "text": "Una película genial"}]}'
    )
    mock_complete = AsyncMock(return_value=(json_response, None))
    mock_provider.complete = mock_complete  # type: ignore

    translator = Translator(provider=mock_provider)
    app.state.translator = translator

    req = TranslateRequest(
        target_lang=SupportedLanguage.SPANISH,
        items=[
            TranslateItem(id="item-1", text="Hello world"),
            TranslateItem(id="item-2", text="A great movie"),
        ],
    )

    res1 = asyncio.run(translate(req, caller="api-gateway"))
    assert len(res1.items) == 2
    assert res1.items[0].status == "ok"
    assert res1.items[0].text == "Hola mundo"
    assert mock_complete.call_count == 1

    res2 = asyncio.run(translate(req, caller="api-gateway"))
    assert len(res2.items) == 2
    assert res2.items[0].text == "Hola mundo"
    assert mock_complete.call_count == 1


def test_endpoint_protected_terms_retry_and_partial_failure(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(main, "LLM_API_KEY", "valid_dummy_key")

    mock_provider = GeminiProvider(api_key="valid_dummy_key")

    first_resp = '{"translations": [{"id": "item-1", "text": "Película dirigida por Quentin"}]}'
    retry_resp = '{"translations": [{"id": "item-1", "text": "Película por Quentin"}]}'

    mock_complete = AsyncMock(side_effect=[(first_resp, None), (retry_resp, None)])
    mock_provider.complete = mock_complete  # type: ignore

    translator = Translator(provider=mock_provider)
    app.state.translator = translator

    req = TranslateRequest(
        target_lang=SupportedLanguage.SPANISH,
        items=[
            TranslateItem(id="item-1", text="Movie directed by Quentin Tarantino"),
        ],
        protected_terms=["Quentin Tarantino"],
    )

    res = asyncio.run(translate(req, caller="api-gateway"))
    assert res.items[0].status == "failed"
    assert res.items[0].text == "Movie directed by Quentin Tarantino"
    assert mock_complete.call_count == 2


def test_endpoint_provider_rate_limited(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(main, "LLM_API_KEY", "valid_dummy_key")

    mock_provider = GeminiProvider(api_key="valid_dummy_key")
    mock_complete = AsyncMock(
        return_value=(
            None,
            LlmBatchError(code="RATE_LIMITED", detail="Too Many Requests", retryable=True),
        )
    )
    mock_provider.complete = mock_complete  # type: ignore

    translator = Translator(provider=mock_provider)
    app.state.translator = translator

    req = TranslateRequest(
        target_lang=SupportedLanguage.SPANISH,
        items=[TranslateItem(id="1", text="Hello")],
    )

    with pytest.raises(HTTPException) as exc:
        asyncio.run(translate(req, caller="api-gateway"))

    assert exc.value.status_code == 429
    assert exc.value.headers.get("Retry-After") == "5"
    assert exc.value.detail["error"] == "provider_rate_limited"

