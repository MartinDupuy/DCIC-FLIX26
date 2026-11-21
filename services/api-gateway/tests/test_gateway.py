import json
from unittest.mock import AsyncMock

import httpx
from fastapi import status
from fastapi.testclient import TestClient
from main import app, get_http_client

client = TestClient(app)


def test_root():
    response = client.get("/")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["service"] == "api-gateway"
    assert data["status"] == "running"


def test_health_healthy():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(200, json={"status": "healthy"})
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/health")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["status"] == "healthy"
        assert data["service"] == "api-gateway"
    finally:
        app.dependency_overrides.clear()


def test_health_unhealthy_when_service_fails():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    # Uno de los servicios devuelve 503
    mock_resp = httpx.Response(503, json={"status": "unhealthy"})
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        # Reset cache
        import main
        main._cache_timestamp = 0.0

        response = client.get("/health")
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["status"] == "unhealthy"
    finally:
        app.dependency_overrides.clear()


def test_api_status():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(200, json={"status": "healthy"})
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        import main
        main._cache_timestamp = 0.0

        response = client.get("/api/status")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert "phase" in data
        assert "progress" in data
        assert "recommender_ready" in data
        assert "services" in data
        assert data["gateway"] == "healthy"
    finally:
        app.dependency_overrides.clear()


def test_proxy_movies_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {
        "items": [{"id": "m1", "title": "The Matrix"}],
        "total": 1,
        "page": 1,
        "page_size": 24,
        "total_pages": 1,
    }
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies?genre=Action&title_search=Matrix&page=1&page_size=24")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload

        # Verificar llamada hacia catalog-service
        call_args = mock_client.get.call_args
        assert call_args[0][0] == "http://catalog-service:8000/movies"
        assert call_args[1]["params"] == {
            "page": 1,
            "page_size": 24,
            "genre": "Action",
            "title_search": "Matrix",
        }
    finally:
        app.dependency_overrides.clear()


def test_proxy_movie_detail_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {"id": "m1", "title": "The Matrix", "plot": "Sci-fi classic"}
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies/m1")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload

        call_args = mock_client.get.call_args
        assert call_args[0][0] == "http://catalog-service:8000/movies/m1"
    finally:
        app.dependency_overrides.clear()


def test_proxy_movie_detail_not_found():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(
        404,
        content=json.dumps({"detail": "Película no encontrada"}).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies/nonexistent")
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert response.json() == {"detail": "Película no encontrada"}
    finally:
        app.dependency_overrides.clear()


def test_proxy_movie_reviews_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {
        "items": [{"id": "r1", "movie_id": "m1", "user_name": "Alice", "rating": 9}],
        "total": 1,
        "page": 1,
        "page_size": 10,
        "total_pages": 1,
    }
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get(
            "/api/movies/m1/reviews?page=1&page_size=10&sort_by=rating&sort_dir=desc"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload

        call_args = mock_client.get.call_args
        assert call_args[0][0] == "http://catalog-service:8000/movies/m1/reviews"
        assert call_args[1]["params"] == {
            "page": 1,
            "page_size": 10,
            "sort_by": "rating",
            "sort_dir": "desc",
        }
    finally:
        app.dependency_overrides.clear()


def test_proxy_genres_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    genres = ["Action", "Drama", "Sci-Fi"]
    mock_resp = httpx.Response(
        200,
        content=json.dumps(genres).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/genres")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == genres

        call_args = mock_client.get.call_args
        assert call_args[0][0] == "http://catalog-service:8000/genres"
    finally:
        app.dependency_overrides.clear()


def test_proxy_timeout_returns_504():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.side_effect = httpx.TimeoutException("Timeout")

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies")
        assert response.status_code == status.HTTP_504_GATEWAY_TIMEOUT
        assert "Tiempo de espera agotado" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_proxy_connection_error_returns_502():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.side_effect = httpx.ConnectError("Connection refused")

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies")
        assert response.status_code == status.HTTP_502_BAD_GATEWAY
        assert "Fallo de conexión hacia catalog-service" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_audit_not_exposed():
    """El gateway no debe exponer endpoints de auditoría ni administrativos."""
    response = client.get("/api/audit")
    assert response.status_code == status.HTTP_404_NOT_FOUND
    response = client.get("/api/audit/summary")
    assert response.status_code == status.HTTP_404_NOT_FOUND
