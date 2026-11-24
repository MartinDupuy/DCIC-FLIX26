from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from flix_common.contracts.translation import (
    ROUTE_API_TRANSLATE,
    SupportedLanguage,
    TranslateItem,
    TranslateItemResult,
    TranslateRequest,
    TranslateResponse,
    TranslationErrorCode,
    TranslationItemStatus,
)
from main import app, get_http_client

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_overrides():
    yield
    app.dependency_overrides.clear()


def test_translate_proxy_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    expected_response = TranslateResponse(
        items=[
            TranslateItemResult(
                id="synopsis",
                text="Texto traducido exitosamente",
                status=TranslationItemStatus.OK,
            )
        ],
    )
    mock_client.post.return_value = httpx.Response(
        200,
        json=expected_response.model_dump(),
        headers={"content-type": "application/json"},
    )
    app.dependency_overrides[get_http_client] = lambda: mock_client

    payload = TranslateRequest(
        target_lang=SupportedLanguage.SPANISH,
        items=[TranslateItem(id="synopsis", text="Original text")],
        protected_terms=["Inception"],
    )

    response = client.post(
        ROUTE_API_TRANSLATE,
        json=payload.model_dump(),
        headers={"x-request-id": "custom-trace-id"},
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert len(data["items"]) == 1
    assert data["items"][0]["id"] == "synopsis"
    assert data["items"][0]["text"] == "Texto traducido exitosamente"
    assert data["items"][0]["status"] == "ok"

    # Verify call arguments
    mock_client.post.assert_called_once()
    call_args, call_kwargs = mock_client.post.call_args
    assert "/translate" in call_args[0]
    assert call_kwargs["headers"]["X-Request-ID"] == "custom-trace-id"
    assert call_kwargs["timeout"] == 30.0


def test_translate_proxy_rate_limited():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        429,
        json={
            "error": TranslationErrorCode.PROVIDER_RATE_LIMITED.value,
            "detail": "Cuota excedida",
        },
        headers={"retry-after": "45", "content-type": "application/json"},
    )
    app.dependency_overrides[get_http_client] = lambda: mock_client

    payload = TranslateRequest(
        target_lang=SupportedLanguage.FRENCH,
        items=[TranslateItem(id="p1", text="Hello")],
    )

    response = client.post(ROUTE_API_TRANSLATE, json=payload.model_dump())
    assert response.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert response.headers.get("retry-after") == "45"
    data = response.json()
    assert data["error"] == "provider_rate_limited"


def test_translate_proxy_service_unavailable():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        503,
        json={
            "error": TranslationErrorCode.LLM_NOT_CONFIGURED.value,
            "detail": "Falta API key",
        },
        headers={"content-type": "application/json"},
    )
    app.dependency_overrides[get_http_client] = lambda: mock_client

    payload = TranslateRequest(
        target_lang=SupportedLanguage.GERMAN,
        items=[TranslateItem(id="p1", text="Hello")],
    )

    response = client.post(ROUTE_API_TRANSLATE, json=payload.model_dump())
    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    data = response.json()
    assert data["error"] == "llm_not_configured"


def test_translate_proxy_timeout():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = httpx.TimeoutException("Timeout after 30s")
    app.dependency_overrides[get_http_client] = lambda: mock_client

    payload = TranslateRequest(
        target_lang=SupportedLanguage.ITALIAN,
        items=[TranslateItem(id="p1", text="Hello")],
    )

    response = client.post(ROUTE_API_TRANSLATE, json=payload.model_dump())
    assert response.status_code == status.HTTP_504_GATEWAY_TIMEOUT
    data = response.json()
    assert data["error"] == "provider_unavailable"


def test_translate_proxy_connection_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.side_effect = httpx.ConnectError("Connection refused")
    app.dependency_overrides[get_http_client] = lambda: mock_client

    payload = TranslateRequest(
        target_lang=SupportedLanguage.PORTUGUESE,
        items=[TranslateItem(id="p1", text="Hello")],
    )

    response = client.post(ROUTE_API_TRANSLATE, json=payload.model_dump())
    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    data = response.json()
    assert data["error"] == "provider_unavailable"


def test_translate_proxy_invalid_output_schema():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.post.return_value = httpx.Response(
        200,
        json={"unexpected": "structure"},
        headers={"content-type": "application/json"},
    )
    app.dependency_overrides[get_http_client] = lambda: mock_client

    payload = TranslateRequest(
        target_lang=SupportedLanguage.SPANISH,
        items=[TranslateItem(id="p1", text="Hello")],
    )

    response = client.post(ROUTE_API_TRANSLATE, json=payload.model_dump())
    assert response.status_code == status.HTTP_502_BAD_GATEWAY
    data = response.json()
    assert data["error"] == "invalid_output"


def test_translate_proxy_validation_error():
    # Empty items list violates constraints
    invalid_payload = {"target_lang": "es", "items": []}
    response = client.post(ROUTE_API_TRANSLATE, json=invalid_payload)
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
