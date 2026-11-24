import asyncio
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from catalog_client import CatalogClient, CatalogClientError
from flix_common.contracts.chat import (
    ChatIntent,
    ChatMessage,
    ChatRole,
)
from planner_prompt import (
    build_planner_prompt,
    parse_planner_response,
)


def test_build_planner_prompt():
    messages = [
        ChatMessage(role=ChatRole.USER, content="¿Películas de ciencia ficción <90s>?"),
        ChatMessage(role=ChatRole.ASSISTANT, content="Claro, tenemos varias."),
        ChatMessage(role=ChatRole.USER, content="Recomendame las mejores."),
    ]
    prompt = build_planner_prompt(messages, user_name="Martín")
    assert '<user_profile name="Martín" />' in prompt
    assert "<conversation_history>" in prompt
    assert '<turn role="user">¿Películas de ciencia ficción &lt;90s&gt;?</turn>' in prompt
    assert '<turn role="assistant">Claro, tenemos varias.</turn>' in prompt
    assert "</conversation_history>" in prompt


def test_parse_planner_response_recommend():
    raw_json = """{
        "intent": "recommend",
        "genres": ["Sci-Fi", "Action"],
        "year_from": 1990,
        "year_to": 1999,
        "min_rating": 8.0,
        "sort_by": "imdb_rating",
        "keywords": ["giro inesperado", "realidad simulada"],
        "titles": []
    }"""
    plan = parse_planner_response(raw_json, "Recomendame algo de los 90")
    assert plan.intent == ChatIntent.RECOMMEND
    assert plan.genres == ["Sci-Fi", "Action"]
    assert plan.year_from == 1990
    assert plan.year_to == 1999
    assert plan.min_rating == 8.0
    assert plan.sort_by == "imdb_rating"
    assert "giro inesperado" in plan.keywords


def test_parse_planner_response_compare():
    raw_json = """{
        "intent": "compare",
        "genres": ["Sci-Fi"],
        "titles": ["Inception", "Interstellar"],
        "keywords": ["tiempo", "espacio"]
    }"""
    plan = parse_planner_response(raw_json)
    assert plan.intent == ChatIntent.COMPARE
    assert plan.titles == ["Inception", "Interstellar"]


def test_parse_planner_response_other():
    raw_json = """{
        "intent": "other",
        "direct_reply": "¡Hola! Soy tu asistente cinéfilo. ¿En qué película te ayudo?"
    }"""
    plan = parse_planner_response(raw_json)
    assert plan.intent == ChatIntent.OTHER
    assert "asistente cinéfilo" in (plan.direct_reply or "")


def test_parse_planner_response_markdown_fences():
    raw_with_fences = """```json
    {
        "intent": "recommend",
        "genres": ["Comedy"],
        "year_from": 2000
    }
    ```"""
    plan = parse_planner_response(raw_with_fences)
    assert plan.intent == ChatIntent.RECOMMEND
    assert plan.genres == ["Comedy"]
    assert plan.year_from == 2000


def test_parse_planner_response_invalid_fallback():
    # Ante respuesta corrupta o texto plano sin JSON, se activa el respaldo (E6b-P1)
    bad_output = "No pude procesar la solicitud en formato JSON adecuado."
    plan = parse_planner_response(bad_output, last_user_message="Quiero ver algo bueno")
    assert plan.intent == ChatIntent.RECOMMEND
    assert plan.genres == []
    assert plan.year_from is None
    assert "Quiero ver algo bueno" in plan.keywords


def test_catalog_client_get_candidates_success():
    async def _run():
        mock_candidates = [
            {
                "id": "m1",
                "title": "The Matrix",
                "year": 1999,
                "genres": ["Action", "Sci-Fi"],
                "imdb_rating": 8.7,
                "overview": "A computer hacker...",
            }
        ]

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = mock_candidates

        mock_http_client = AsyncMock(spec=httpx.AsyncClient)
        mock_http_client.get.return_value = mock_resp

        client = CatalogClient(base_url="http://catalog-service:8000", client=mock_http_client)
        candidates = await client.get_candidates(
            genre="Sci-Fi", year_from=1990, year_to=1999, min_rating=8.0
        )

        assert len(candidates) == 1
        assert candidates[0].id == "m1"
        assert candidates[0].title == "The Matrix"
        assert candidates[0].imdb_rating == 8.7

        mock_http_client.get.assert_awaited_once()

    asyncio.run(_run())


def test_catalog_client_errors():
    async def _run():
        mock_http_client = AsyncMock(spec=httpx.AsyncClient)
        mock_http_client.get.side_effect = httpx.TimeoutException("Timeout")

        client = CatalogClient(base_url="http://catalog-service:8000", client=mock_http_client)
        with pytest.raises(CatalogClientError) as exc_info:
            await client.get_candidates(genre="Action")

        assert exc_info.value.status_code == 504
        assert exc_info.value.retryable is True

    asyncio.run(_run())
