"""Pruebas unitarias para ModelManager (F5): warm start, pull con progreso y fallos."""

import asyncio
import json

import httpx
from model_manager import ModelManager


def test_model_manager_warm_start_skips_pull() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:1.5b"}]})
        if request.url.path == "/api/chat":
            return httpx.Response(200, json={"message": {"content": "OK"}})
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    mgr = ModelManager(
        provider_name="ollama",
        model="qwen2.5:1.5b",
        base_url="http://localhost:11434",
        client=client,
    )
    asyncio.run(mgr.ensure_ready())
    asyncio.run(client.aclose())

    assert mgr.model_ready is True
    assert mgr.stage == "ready"
    assert mgr.download_progress == 100.0
    assert mgr.error is None
    assert "POST /api/pull" not in calls
    assert "POST /api/chat" in calls


def test_model_manager_cold_start_pulls_with_progress() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        if request.url.path == "/api/pull":
            lines = "\n".join(
                [
                    json.dumps({"status": "downloading", "completed": 50, "total": 100}),
                    json.dumps({"status": "downloading", "completed": 100, "total": 100}),
                    json.dumps({"status": "success"}),
                ]
            )
            return httpx.Response(200, content=lines.encode("utf-8"))
        if request.url.path == "/api/chat":
            return httpx.Response(200, json={"message": {"content": "OK"}})
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    mgr = ModelManager(
        provider_name="ollama",
        model="qwen2.5:1.5b",
        base_url="http://localhost:11434",
        client=client,
    )
    asyncio.run(mgr.ensure_ready())
    asyncio.run(client.aclose())

    assert mgr.model_ready is True
    assert mgr.stage == "ready"
    assert mgr.download_progress == 100.0
    assert mgr.ready_event.is_set() is True


def test_model_manager_handles_ollama_unreachable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    mgr = ModelManager(
        provider_name="ollama",
        model="qwen2.5:1.5b",
        base_url="http://localhost:11434",
        client=client,
    )
    asyncio.run(mgr.ensure_ready())
    asyncio.run(client.aclose())

    assert mgr.model_ready is False
    assert mgr.stage == "failed"
    assert mgr.error is not None
    assert mgr.ready_event.is_set() is True
