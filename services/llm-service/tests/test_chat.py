import asyncio
from unittest.mock import AsyncMock

import pytest
from auth import clear_token_cache
from catalog_client import CatalogClient
from chat_generator_prompt import parse_generator_response
from chat_orchestrator import ChatOrchestrator, ChatRateLimiter, ChatServiceError
from fastapi import HTTPException
from flix_common.contracts.chat import (
    ChatErrorCode,
    ChatMessage,
    ChatRequest,
    ChatRole,
)
from flix_common.contracts.data_reader import CatalogCandidate
from flix_common.contracts.llm import LlmBatchError
from main import chat
from provider import GeminiProvider

TEST_TOKEN = "test_chat_secret_token_456"


@pytest.fixture(autouse=True)
def setup_auth(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_SERVICE_TOKEN", TEST_TOKEN)
    clear_token_cache()


def test_anti_hallucination_validation_discards_unknown_ids():
    valid_candidates = [
        CatalogCandidate(
            id="m_real_1",
            title="The Matrix",
            year=1999,
            genres=["Sci-Fi"],
            imdb_rating=8.7,
            overview="A hacker...",
        ),
        CatalogCandidate(
            id="m_real_2",
            title="Terminator 2",
            year=1991,
            genres=["Action"],
            imdb_rating=8.5,
            overview="A cyborg...",
        ),
    ]

    # Modelo simulado que inventa una película "m_fake_999" (alucinación)
    raw_gen = """{
        "reply": "Te recomiendo estas tres películas:",
        "picks": [
            {
                "movie_id": "m_real_1",
                "title": "The Matrix",
                "year": 1999,
                "justification": "Clásico indiscutible."
            },
            {
                "movie_id": "m_fake_999",
                "title": "Fake Movie That Does Not Exist",
                "year": 1995,
                "justification": "Pura alucinación."
            },
            {
                "movie_id": "m_real_2",
                "title": "Terminator 2",
                "year": 1991,
                "justification": "Excelente acción."
            }
        ]
    }"""

    response = parse_generator_response(raw_gen, valid_candidates)
    assert len(response.picks) == 2
    assert response.picks[0].movie_id == "m_real_1"
    assert response.picks[1].movie_id == "m_real_2"
    assert not any(p.movie_id == "m_fake_999" for p in response.picks)


def test_chat_orchestrator_other_intent_bypasses_catalog():
    async def _run():
        mock_provider = AsyncMock(spec=GeminiProvider)
        mock_provider.complete.return_value = (
            '{"intent": "other", "direct_reply": "¡Hola! ¿Qué película te interesa?"}',
            None,
        )

        mock_catalog = AsyncMock(spec=CatalogClient)

        orchestrator = ChatOrchestrator(
            provider=mock_provider,
            catalog_client=mock_catalog,
        )

        req = ChatRequest(
            messages=[ChatMessage(role=ChatRole.USER, content="Hola")],
        )

        resp = await orchestrator.handle_chat(req)
        assert resp.reply == "¡Hola! ¿Qué película te interesa?"
        assert resp.picks == []

        # Verificar que NO se consultó el catálogo ni se hizo segunda llamada LLM (E6b-P1)
        mock_catalog.get_candidates.assert_not_called()
        assert mock_provider.complete.await_count == 1

    asyncio.run(_run())


def test_chat_orchestrator_full_recommendation():
    async def _run():
        mock_provider = AsyncMock(spec=GeminiProvider)
        # Paso 1: planificador
        plan_json = (
            '{"intent": "recommend", "genres": ["Sci-Fi"], "year_from": 1990, "year_to": 1999}'
        )
        # Paso 3: generador
        gen_json = """{
            "reply": "Te sugiero The Matrix:",
            "picks": [
                {
                    "movie_id": "m1",
                    "title": "The Matrix",
                    "year": 1999,
                    "justification": "Giro de realidad simulada."
                }
            ]
        }"""
        mock_provider.complete.side_effect = [
            (plan_json, None),
            (gen_json, None),
        ]

        mock_catalog = AsyncMock(spec=CatalogClient)
        mock_catalog.get_candidates.return_value = [
            CatalogCandidate(
                id="m1",
                title="The Matrix",
                year=1999,
                genres=["Sci-Fi"],
                imdb_rating=8.7,
                overview="A hacker...",
            )
        ]

        orchestrator = ChatOrchestrator(
            provider=mock_provider,
            catalog_client=mock_catalog,
        )

        req = ChatRequest(
            messages=[ChatMessage(role=ChatRole.USER, content="Ciencia ficción 90s")],
        )

        resp = await orchestrator.handle_chat(req)
        assert len(resp.picks) == 1
        assert resp.picks[0].title == "The Matrix"
        assert resp.picks[0].movie_id == "m1"
        assert mock_catalog.get_candidates.await_count >= 1
        assert mock_provider.complete.await_count == 2

    asyncio.run(_run())


def test_chat_orchestrator_missing_api_key():
    async def _run():
        mock_provider = AsyncMock(spec=GeminiProvider)
        mock_provider.complete.return_value = (
            None,
            LlmBatchError(code="MISSING_API_KEY", detail="Key not set", retryable=False),
        )
        mock_catalog = AsyncMock(spec=CatalogClient)

        orchestrator = ChatOrchestrator(
            provider=mock_provider,
            catalog_client=mock_catalog,
        )

        req = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="Hola")])
        with pytest.raises(ChatServiceError) as exc_info:
            await orchestrator.handle_chat(req)

        assert exc_info.value.code == ChatErrorCode.LLM_NOT_CONFIGURED
        assert exc_info.value.status_code == 503

    asyncio.run(_run())


def test_chat_orchestrator_rate_limit():
    async def _run():
        limiter = ChatRateLimiter(max_requests=2, window_seconds=60.0)
        mock_provider = AsyncMock(spec=GeminiProvider)
        mock_provider.complete.return_value = ('{"intent": "other", "direct_reply": "Ok"}', None)
        mock_catalog = AsyncMock(spec=CatalogClient)

        orchestrator = ChatOrchestrator(
            provider=mock_provider,
            catalog_client=mock_catalog,
            rate_limiter=limiter,
        )

        req = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="Pregunta")])

        # Primeras 2 permitidas
        await orchestrator.handle_chat(req)
        await orchestrator.handle_chat(req)

        # 3ra debe lanzar 429 con retry_after
        with pytest.raises(ChatServiceError) as exc_info:
            await orchestrator.handle_chat(req)

        assert exc_info.value.code == ChatErrorCode.PROVIDER_RATE_LIMITED
        assert exc_info.value.status_code == 429
        assert exc_info.value.retry_after is not None

    asyncio.run(_run())


def test_chat_endpoint_missing_token():
    # Invocación directa a la función sin token o sin clave
    async def _run():
        req = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="Hola")])
        # Con LLM_API_KEY vacía debe responder 503 llm_not_configured
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("LLM_PROVIDER", "gemini")
            mp.setenv("LLM_API_KEY", "")
            with pytest.raises(HTTPException) as exc_info:
                await chat(request=req, caller="gateway")
            assert exc_info.value.status_code == 503
            assert exc_info.value.detail["error"] == "llm_not_configured"

    asyncio.run(_run())


def test_parse_generator_response_never_leaks_truncated_json():
    raw_truncated = (
        '{"reply": "¡Hola! Aquí tienes un resumen breve.", '
        '"picks": [{"movie_id": "m1", "title": "Matrix", "justification": "Se cortó'
    )
    resp = parse_generator_response(raw_truncated, [])
    assert resp.reply == "¡Hola! Aquí tienes un resumen breve."
    assert not resp.reply.lstrip().startswith("{")
    assert resp.picks == []


def test_compare_intent_with_titles_skips_broad_genre_fallback():
    async def _run():
        mock_provider = AsyncMock(spec=GeminiProvider)
        mock_provider.complete.side_effect = [
            (
                '{"intent": "compare", "titles": ["Inception", "Interstellar"], '
                '"genres": [], "keywords": []}',
                None,
            ),
            (
                '{"reply": "Ninguna de las dos figura en el catálogo.", "picks": []}',
                None,
            ),
        ]
        mock_catalog = AsyncMock(spec=CatalogClient)
        mock_catalog.get_candidates.return_value = []

        orch = ChatOrchestrator(provider=mock_provider, catalog_client=mock_catalog)
        req = ChatRequest(
            messages=[
                ChatMessage(
                    role=ChatRole.USER,
                    content="¿Qué tienen en común Inception e Interstellar?",
                )
            ]
        )
        resp = await orch.handle_chat(req)
        assert resp.picks == []
        # Solo buscó los 2 títulos específicos, sin fallback amplio sin género
        assert mock_catalog.get_candidates.await_count == 2

    asyncio.run(_run())


def test_parse_generator_response_matches_valid_candidate_by_title_when_id_garbled():
    c1 = CatalogCandidate(
        id="573a139bf29313caabcf3d23",
        title="The Matrix",
        year=1999,
        genres=["Sci-Fi", "Action"],
        imdb_rating=8.7,
        overview="A hacker discovers simulated reality.",
    )
    raw_gen = (
        '{"reply": "Te recomiendo este clásico.", '
        '"picks": [{"movie_id": "id_cortado", "title": "The Matrix", "year": 1999, '
        '"justification": "Obra clave de ciencia ficción."}]}'
    )
    resp = parse_generator_response(raw_gen, [c1])
    assert len(resp.picks) == 1
    assert resp.picks[0].movie_id == "573a139bf29313caabcf3d23"
    assert resp.picks[0].title == "The Matrix"


def test_recommend_attaches_top_candidates_when_model_omits_picks():
    async def _run():
        mock_provider = AsyncMock(spec=GeminiProvider)
        mock_provider.complete.side_effect = [
            ('{"intent": "recommend", "genres": ["Sci-Fi"], "titles": []}', None),
            ('{"reply": "Aquí tienes buenas opciones de ciencia ficción.", "picks": []}', None),
        ]
        cand = CatalogCandidate(
            id="m_sci_1",
            title="Blade Runner",
            year=1982,
            genres=["Sci-Fi"],
            imdb_rating=8.1,
            overview="A blade runner hunts replicants.",
        )
        mock_catalog = AsyncMock(spec=CatalogClient)
        mock_catalog.get_candidates.return_value = [cand]

        orch = ChatOrchestrator(provider=mock_provider, catalog_client=mock_catalog)
        req = ChatRequest(
            messages=[
                ChatMessage(role=ChatRole.USER, content="Recomendame algo de ciencia ficción")
            ]
        )
        resp = await orch.handle_chat(req)
        assert len(resp.picks) == 1
        assert resp.picks[0].movie_id == "m_sci_1"

    asyncio.run(_run())
