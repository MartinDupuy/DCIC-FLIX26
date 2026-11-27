"""Pruebas unitarias para OllamaProvider (F2) con HTTP simulado."""

import asyncio
import json

import httpx
from flix_common.contracts.llm import (
    LLM_ERR_TIMEOUT,
    LLM_ERR_UNAVAILABLE,
    ImputationFailureReason,
    ReviewForImputation,
)
from ollama_provider import OllamaProvider
from provider import LlmProvider, build_provider


def test_ollama_provider_valid_structured_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "qwen2.5:1.5b"
        assert body["stream"] is False
        assert isinstance(body["format"], dict)
        content = json.dumps(
            [
                {
                    "review_id": "r1",
                    "rating": 5,
                    "justification": "Excelente dirección y ritmo narrativo.",
                },
                {
                    "review_id": "r2",
                    "rating": None,
                    "justification": "Comentario puramente descriptivo sin valoración.",
                },
            ]
        )
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OllamaProvider(
        base_url="http://localhost:11434",
        model="qwen2.5:1.5b",
        client=client,
        base_delay=0.0,
    )
    assert isinstance(provider, LlmProvider)

    reviews = [
        ReviewForImputation(review_id="r1", review_text="Masterpiece!"),
        ReviewForImputation(review_id="r2", review_text="Released in 2010."),
    ]
    payload, err = asyncio.run(provider.generate_ratings(reviews, batch_id="b_ok"))
    asyncio.run(client.aclose())

    assert err is None
    assert payload is not None
    assert len(payload.results) == 1
    assert payload.results[0].rating == 5
    assert len(payload.failed) == 1
    assert payload.failed[0].reason == ImputationFailureReason.AMBIGUOUS


def test_ollama_provider_invalid_json_marks_unparseable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"message": {"role": "assistant", "content": "texto no json"}}
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OllamaProvider(
        base_url="http://localhost:11434",
        model="qwen2.5:1.5b",
        client=client,
        base_delay=0.0,
    )
    reviews = [ReviewForImputation(review_id="r1", review_text="Great film")]
    payload, err = asyncio.run(provider.generate_ratings(reviews, batch_id="b_bad_json"))
    asyncio.run(client.aclose())

    assert err is None
    assert payload is not None
    assert len(payload.results) == 0
    assert len(payload.failed) == 1
    assert payload.failed[0].reason == ImputationFailureReason.UNPARSEABLE


def test_ollama_provider_model_not_found() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'missing' not found"})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    provider = OllamaProvider(
        base_url="http://localhost:11434",
        model="missing",
        client=client,
        base_delay=0.0,
    )
    reviews = [ReviewForImputation(review_id="r1", review_text="Great film")]
    payload, err = asyncio.run(provider.generate_ratings(reviews, batch_id="b_404"))
    asyncio.run(client.aclose())

    assert payload is None
    assert err is not None
    assert err.code == "MODEL_NOT_FOUND"
    assert err.retryable is False


def test_ollama_provider_timeout_and_unavailable() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    t_client = httpx.AsyncClient(transport=httpx.MockTransport(timeout_handler))
    t_provider = OllamaProvider(
        base_url="http://localhost:11434",
        model="qwen2.5:1.5b",
        client=t_client,
        max_retries=2,
        base_delay=0.0,
    )
    reviews = [ReviewForImputation(review_id="r1", review_text="Great film")]
    _, err_to = asyncio.run(t_provider.generate_ratings(reviews, batch_id="b_to"))
    asyncio.run(t_client.aclose())

    assert err_to is not None
    assert err_to.code == LLM_ERR_TIMEOUT
    assert err_to.retryable is True

    def conn_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    c_client = httpx.AsyncClient(transport=httpx.MockTransport(conn_handler))
    c_provider = OllamaProvider(
        base_url="http://localhost:11434",
        model="qwen2.5:1.5b",
        client=c_client,
        max_retries=2,
        base_delay=0.0,
    )
    _, err_conn = asyncio.run(c_provider.generate_ratings(reviews, batch_id="b_conn"))
    asyncio.run(c_client.aclose())

    assert err_conn is not None
    assert err_conn.code == LLM_ERR_UNAVAILABLE
    assert err_conn.retryable is True


def test_build_provider_ollama_and_complete() -> None:
    prov = build_provider(
        provider_name="ollama",
        model="qwen2.5:1.5b",
        base_url="http://ollama:11434",
    )
    assert prov.provider_name == "ollama"
    assert prov.model == "qwen2.5:1.5b"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"role": "assistant", "content": '{"ok": 1}'}})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    ol_prov = OllamaProvider(client=client, base_delay=0.0)
    raw, err = asyncio.run(ol_prov.complete("hola", system_instruction="sys"))
    asyncio.run(client.aclose())
    assert err is None
    assert raw == '{"ok": 1}'
