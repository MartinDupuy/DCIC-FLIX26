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

    async def mock_get(url, **kwargs):
        if str(url).endswith("/status") and "catalog" in str(url):
            return httpx.Response(
                200,
                json={
                    "phase": "indexing",
                    "progress": 85,
                    "recommender_ready": False,
                    "detail": "Indexando géneros",
                    "timestamp": "2026-11-21T00:00:00Z",
                },
            )
        return httpx.Response(200, json={"status": "healthy"})

    mock_client.get.side_effect = mock_get

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        import main

        main._cache_timestamp = 0.0

        response = client.get("/api/status")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["phase"] == "indexing"
        assert data["progress"] == 85
        assert data["recommender_ready"] is False
        assert data["detail"] == "Indexando géneros"
        assert data["services"]["catalog"] == "healthy"
        assert data["gateway"] == "healthy"
    finally:
        app.dependency_overrides.clear()


def test_api_status_catalog_unreachable():
    mock_client = AsyncMock(spec=httpx.AsyncClient)

    async def mock_get(url, **kwargs):
        if "catalog" in str(url):
            raise httpx.ConnectError("Connection refused")
        return httpx.Response(200, json={"status": "healthy"})

    mock_client.get.side_effect = mock_get

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        import main

        main._cache_timestamp = 0.0

        response = client.get("/api/status")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["phase"] == "cleaning"
        assert data["progress"] == 0
        assert data["recommender_ready"] is False
        assert data["services"]["catalog"] == "unreachable"
        assert data["gateway"] == "degraded"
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


def test_proxy_movies_with_media_type():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {"items": [], "total": 0, "page": 1, "page_size": 24, "total_pages": 0}
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies?media_type=series")
        assert response.status_code == status.HTTP_200_OK
        call_args = mock_client.get.call_args
        assert call_args[1]["params"] == {
            "page": 1,
            "page_size": 24,
            "media_type": "series",
        }

        res_invalid = client.get("/api/movies?media_type=invalid")
        assert res_invalid.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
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


def test_raw_audit_endpoint_not_found():
    """El endpoint base /api/audit no existe."""
    response = client.get("/api/audit")
    assert response.status_code == status.HTTP_404_NOT_FOUND


def test_proxy_audit_summary_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {
        "total_anomalies": 10,
        "anomalies_by_type": {"trash_reviews": 10},
        "breakdown": {},
    }
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/audit/summary")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload

        call_args = mock_client.get.call_args
        assert call_args[0][0] == "http://catalog-service:8000/audit/summary"
    finally:
        app.dependency_overrides.clear()


def test_proxy_audit_details_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {
        "items": [{"id": "audit-1", "anomaly_type": "trash_reviews"}],
        "next_cursor": None,
        "has_more": False,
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
            "/api/audit/details?anomaly_type=trash_reviews&entity_type=review&after=cursor-1&limit=20"
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload

        call_args = mock_client.get.call_args
        assert call_args[0][0] == "http://catalog-service:8000/audit/details"
        assert call_args[1]["params"] == {
            "limit": 20,
            "anomaly_type": "trash_reviews",
            "entity_type": "review",
            "after": "cursor-1",
        }
    finally:
        app.dependency_overrides.clear()


def test_simulate_cold_start_removed_404():
    """El endpoint /api/dev/simulate-cold-start fue removido y responde 404."""
    response = client.post("/api/dev/simulate-cold-start")
    assert response.status_code == status.HTTP_404_NOT_FOUND


# ---------------------------------------------------------------------------
# Tests de Proxy de Usuarios e Interacciones (§7.3, §7.4, C5)
# ---------------------------------------------------------------------------
def test_proxy_users_list_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {
        "items": [{"user_id": "usr_0001", "user_name": "Alice"}],
        "total": 1,
        "page": 1,
        "page_size": 50,
        "total_pages": 1,
    }
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.request.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users?q=alice&page=1&page_size=50")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload
        call_args = mock_client.request.call_args
        assert call_args[0][0] == "GET"
        assert call_args[0][1] == "http://user-service:8000/users"
        assert call_args[1]["params"] == {"page": 1, "page_size": 50, "q": "alice"}
    finally:
        app.dependency_overrides.clear()


def test_proxy_user_by_id_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {"user_id": "usr_0001", "user_name": "Alice"}
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.request.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_0001")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload
        call_args = mock_client.request.call_args
        assert call_args[0][1] == "http://user-service:8000/users/usr_0001"
    finally:
        app.dependency_overrides.clear()


def test_proxy_user_reviews_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {"items": [{"id": "rev_1", "rating": 5}], "total": 1}
    mock_resp = httpx.Response(
        200,
        content=json.dumps(payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.request.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_0001/reviews?page=1&page_size=10")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == payload
        call_args = mock_client.request.call_args
        assert call_args[0][1] == "http://user-service:8000/users/usr_0001/reviews"
    finally:
        app.dependency_overrides.clear()


def test_proxy_interactions_accepted_202():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    payload = {
        "user_id": "usr_0001",
        "movie_id": "mov_001",
        "rating": 5,
        "comment": "Gran obra de arte contemporánea",
    }
    response_payload = {
        "status": "accepted",
        "interaction_id": "uuid-test-123",
        "message": "Interacción recibida y encolada para persistencia",
    }
    mock_resp = httpx.Response(
        202,
        content=json.dumps(response_payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.request.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.post("/api/interactions", json=payload)
        assert response.status_code == status.HTTP_202_ACCEPTED
        assert response.json() == response_payload
        call_args = mock_client.request.call_args
        assert call_args[0][0] == "POST"
        assert call_args[0][1] == "http://user-service:8000/interactions"
        assert call_args[1]["json"] == payload
    finally:
        app.dependency_overrides.clear()


def test_proxy_interactions_transparent_error_codes():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    # Simula 409 Conflict cuando el sistema no está en ready
    err_payload = {"detail": "El sistema se encuentra en fase 'curating'"}
    mock_resp = httpx.Response(
        409,
        content=json.dumps(err_payload).encode("utf-8"),
        headers={"content-type": "application/json"},
    )
    mock_client.request.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.post("/api/interactions", json={})
        assert response.status_code == status.HTTP_409_CONFLICT
        assert response.json() == err_payload
    finally:
        app.dependency_overrides.clear()


def test_proxy_user_service_timeout():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.request.side_effect = httpx.TimeoutException("Timeout")

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users")
        assert response.status_code == status.HTTP_504_GATEWAY_TIMEOUT
        assert "Tiempo de espera agotado" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_proxy_user_service_connection_error():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.request.side_effect = httpx.RequestError("Connection refused")

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users")
        assert response.status_code == status.HTTP_502_BAD_GATEWAY
        assert "Fallo de conexión hacia user-service" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Tests para rutas proxy de recomendaciones (E5 Commit 9)
# ---------------------------------------------------------------------------
SAMPLE_RECOMMENDATIONS_JSON = [
    {
        "movie": {
            "id": "m1",
            "title": "Inception",
            "year": 2010,
            "genres": ["Action", "Sci-Fi"],
            "poster": "http://img.com/p.jpg",
            "imdb_rating": 8.8,
        },
        "score": 0.85,
        "strategy": "content",
        "reason": {
            "strategy": "content",
            "source_movie_id": "m_source",
            "source_movie_title": "Source Movie",
            "shared_genres": ["Action"],
            "shared_directors": ["Christopher Nolan"],
            "shared_cast": [],
        },
    }
]


def test_gateway_recommendations_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(200, json=SAMPLE_RECOMMENDATIONS_JSON)
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_1234/recommendations?limit=5")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert len(data) == 1
        assert data[0]["movie"]["title"] == "Inception"
        assert data[0]["strategy"] == "content"
        assert data[0]["reason"]["shared_directors"] == ["Christopher Nolan"]
    finally:
        app.dependency_overrides.clear()


def test_gateway_recommendations_strategy_types():
    """Verifica que el gateway acepte y serialice los tipos de motivo de recomendación."""
    sample_items = [
        {
            "movie": {"id": "m1", "title": "Film A"},
            "score": 0.9,
            "strategy": "collaborative",
            "reason": {"strategy": "collaborative"},
        },
        {
            "movie": {"id": "m2", "title": "Film B"},
            "score": 0.8,
            "strategy": "popular",
            "reason": {"strategy": "popular"},
        },
        {
            "movie": {"id": "m3", "title": "Film C"},
            "score": 0.7,
            "strategy": "unknown_future_type",
            "reason": {"strategy": "unknown_future_type"},
        },
    ]
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.return_value = httpx.Response(200, json=sample_items)

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_42/recommendations")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert len(data) == 3
        assert data[0]["strategy"] == "collaborative"
        assert data[0]["reason"]["strategy"] == "collaborative"
        assert data[1]["strategy"] == "popular"
        assert data[1]["reason"]["strategy"] == "popular"
        assert data[2]["strategy"] == "unknown_future_type"
        assert data[2]["reason"]["strategy"] == "unknown_future_type"
    finally:
        app.dependency_overrides.clear()


def test_gateway_recommendations_503_translation():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(503, json={"detail": "recommender_not_ready"})
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_1234/recommendations")
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["detail"]["code"] == "RECOMMENDER_NOT_READY"
        assert "aún no está listo" in data["detail"]["message"]
    finally:
        app.dependency_overrides.clear()


def test_gateway_recommendations_404_forwarded():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(404, json={"detail": "Usuario 'usr_999' no encontrado"})
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_999/recommendations")
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert "no encontrado" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_gateway_recommendations_timeout_504():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.side_effect = httpx.TimeoutException("Timeout")

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_1234/recommendations")
        assert response.status_code == status.HTTP_504_GATEWAY_TIMEOUT
        assert "Tiempo de espera agotado" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_gateway_recommendations_connection_error_502():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.side_effect = httpx.RequestError("Connection refused")

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/users/usr_1234/recommendations")
        assert response.status_code == status.HTTP_502_BAD_GATEWAY
        assert "Fallo de conexión hacia recommender-service" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_gateway_user_id_invalid_format_422():
    response = client.get("/api/users/invalid%20user$/recommendations")
    assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_gateway_similar_movies_success():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(200, json=SAMPLE_RECOMMENDATIONS_JSON)
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies/m_1234/similar?limit=3")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert len(data) == 1
        assert data[0]["movie"]["id"] == "m1"
    finally:
        app.dependency_overrides.clear()


def test_gateway_similar_movies_503_translation():
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_resp = httpx.Response(503, json={"detail": "recommender_not_ready"})
    mock_client.get.return_value = mock_resp

    app.dependency_overrides[get_http_client] = lambda: mock_client
    try:
        response = client.get("/api/movies/m_1234/similar")
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["detail"]["code"] == "RECOMMENDER_NOT_READY"
    finally:
        app.dependency_overrides.clear()


