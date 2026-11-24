import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import httpx
from fastapi import Request
from flix_common.contracts.chat import (
    ChatMessage,
    ChatPick,
    ChatRequest,
    ChatResponse,
    ChatRole,
)
from main import chat


def _make_mock_request(request_id: str = "custom-trace-id") -> Request:
    req = MagicMock(spec=Request)
    req.headers = {"x-request-id": request_id}
    return req


def test_chat_proxy_success():
    async def _run():
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        expected_response = ChatResponse(
            reply="Te recomiendo The Matrix:",
            picks=[
                ChatPick(
                    movie_id="m1",
                    title="The Matrix",
                    year=1999,
                    justification="Clásico indiscutible de ciencia ficción.",
                )
            ],
        )
        mock_client.post.return_value = httpx.Response(
            200,
            json=expected_response.model_dump(),
            headers={"content-type": "application/json"},
        )

        payload = ChatRequest(
            messages=[ChatMessage(role=ChatRole.USER, content="Ciencia ficción 90s")],
            user_name="Martín",
        )

        resp = await chat(
            payload=payload,
            raw_request=_make_mock_request("trace-123"),
            client=mock_client,
        )

        assert isinstance(resp, ChatResponse)
        assert resp.reply == "Te recomiendo The Matrix:"
        assert len(resp.picks) == 1
        assert resp.picks[0].title == "The Matrix"

        mock_client.post.assert_called_once()
        call_args, call_kwargs = mock_client.post.call_args
        assert "/chat" in call_args[0]
        assert call_kwargs["headers"]["X-Request-ID"] == "trace-123"
        assert call_kwargs["timeout"] == 60.0

    asyncio.run(_run())


def test_chat_proxy_provider_unavailable_503():
    async def _run():
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        err_payload = {
            "error": "provider_unavailable",
            "detail": "Proveedor no disponible temporalmente",
            "retryable": True,
        }
        mock_client.post.return_value = httpx.Response(
            503,
            json=err_payload,
            headers={"content-type": "application/json"},
        )

        payload = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="Hola")])
        resp = await chat(
            payload=payload,
            raw_request=_make_mock_request(),
            client=mock_client,
        )

        assert resp.status_code == 503
        data = json.loads(resp.body.decode())
        assert data["error"] == "provider_unavailable"
        assert data["retryable"] is True

    asyncio.run(_run())


def test_chat_proxy_rate_limited_429():
    async def _run():
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        err_payload = {
            "error": "provider_rate_limited",
            "detail": "Límite excedido",
            "retryable": True,
        }
        mock_client.post.return_value = httpx.Response(
            429,
            json=err_payload,
            headers={"content-type": "application/json", "retry-after": "15"},
        )

        payload = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="Hola")])
        resp = await chat(
            payload=payload,
            raw_request=_make_mock_request(),
            client=mock_client,
        )

        assert resp.status_code == 429
        assert resp.headers.get("retry-after") == "15"
        data = json.loads(resp.body.decode())
        assert data["error"] == "provider_rate_limited"

    asyncio.run(_run())


def test_chat_proxy_timeout_504():
    async def _run():
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.post.side_effect = httpx.TimeoutException("Timeout connecting to llm-service")

        payload = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="Hola")])
        resp = await chat(
            payload=payload,
            raw_request=_make_mock_request(),
            client=mock_client,
        )

        assert resp.status_code == 504
        data = json.loads(resp.body.decode())
        assert data["error"] == "provider_timeout"
        assert data["retryable"] is True

    asyncio.run(_run())


def test_chat_proxy_connection_error_502():
    async def _run():
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.post.side_effect = httpx.ConnectError("Connection refused")

        payload = ChatRequest(messages=[ChatMessage(role=ChatRole.USER, content="Hola")])
        resp = await chat(
            payload=payload,
            raw_request=_make_mock_request(),
            client=mock_client,
        )

        assert resp.status_code == 502
        data = json.loads(resp.body.decode())
        assert data["error"] == "provider_unavailable"
        assert data["retryable"] is True

    asyncio.run(_run())
