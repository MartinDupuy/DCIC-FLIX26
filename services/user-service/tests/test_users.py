from unittest.mock import MagicMock, patch

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from flix_common.client import DataReaderClientError
from main import app, get_reader_client, invalidate_users_cache

client = TestClient(app)

MOCK_USERS_RAW_PAGE1 = {
    "items": [
        {
            "user_id": "usr_0001",
            "user_name": "Alice Wonderland",
            "user_email": "alice@secret.com",
            "reviews_count": 10,
        },
        {
            "user_id": "usr_0002",
            "user_name": "Bob Builder",
            "user_email": "bob@secret.com",
            "reviews_count": 5,
        },
    ],
    "total": 3,
    "page": 1,
    "page_size": 2,
    "total_pages": 2,
}

MOCK_USERS_RAW_PAGE2 = {
    "items": [
        {
            "user_id": "usr_0010",
            "user_name": "Charlie Chaplin",
            "user_email": "charlie@secret.com",
            "reviews_count": 8,
        },
    ],
    "total": 3,
    "page": 2,
    "page_size": 2,
    "total_pages": 2,
}


@pytest.fixture(autouse=True)
def reset_cache():
    invalidate_users_cache()
    yield
    invalidate_users_cache()


# ---------------------------------------------------------------------------
# Tests de Diagnóstico y Salud
# ---------------------------------------------------------------------------
def test_root():
    response = client.get("/")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["service"] == "user-service"
    assert data["status"] == "running"


@patch("main.get_reader_token")
@patch("main.check_rabbitmq")
@patch("main.check_reader")
def test_health_healthy(mock_check_reader, mock_check_rabbitmq, mock_get_token):
    mock_get_token.return_value = "dummy-token"
    mock_check_rabbitmq.return_value = {"status": "connected"}
    mock_check_reader.return_value = {
        "status": "reachable",
        "reader_status": "healthy",
        "url": "http://data-reader:8000",
    }

    response = client.get("/health")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "user-service"
    assert data["details"]["token_configured"] is True
    assert data["details"]["rabbitmq"]["status"] == "connected"
    assert data["details"]["data_reader"]["status"] == "reachable"


@patch("main.get_reader_token")
@patch("main.check_rabbitmq")
@patch("main.check_reader")
def test_health_unhealthy_rabbitmq(mock_check_reader, mock_check_rabbitmq, mock_get_token):
    mock_get_token.return_value = "dummy-token"
    mock_check_rabbitmq.return_value = {"status": "disconnected", "error": "Connection refused"}
    mock_check_reader.return_value = {"status": "reachable"}

    response = client.get("/health")
    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    data = response.json()
    assert data["status"] == "unhealthy"


@patch("main.get_reader_token")
@patch("main.check_rabbitmq")
@patch("main.check_reader")
def test_health_unhealthy_no_token(mock_check_reader, mock_check_rabbitmq, mock_get_token):
    mock_get_token.return_value = None
    mock_check_rabbitmq.return_value = {"status": "connected"}
    mock_check_reader.return_value = {"status": "reachable"}

    response = client.get("/health")
    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    data = response.json()
    assert data["status"] == "unhealthy"


@patch("main.get_reader_token")
@patch("main.check_rabbitmq")
@patch("main.check_reader")
def test_health_reader_unreachable_non_cascading(
    mock_check_reader, mock_check_rabbitmq, mock_get_token
):
    """Un corte de data-reader no debe degradar el health de user-service a 503."""
    mock_get_token.return_value = "dummy-token"
    mock_check_rabbitmq.return_value = {"status": "connected"}
    mock_check_reader.return_value = {
        "status": "unreachable",
        "url": "http://data-reader:8000",
        "error": "Connection refused",
    }

    response = client.get("/health")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "healthy"
    assert data["details"]["data_reader"]["status"] == "unreachable"


# ---------------------------------------------------------------------------
# Tests de Usuarios y Caché (§7.3 y E4-P5)
# ---------------------------------------------------------------------------
def test_get_users_list_caching_and_email_privacy():
    mock_reader = MagicMock()
    # Simula paginación de 2 páginas
    mock_reader.get_users.side_effect = [MOCK_USERS_RAW_PAGE1, MOCK_USERS_RAW_PAGE2]

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        # Primera llamada: debe consultar al reader y poblar caché
        resp1 = client.get("/users")
        assert resp1.status_code == status.HTTP_200_OK
        data1 = resp1.json()
        assert data1["total"] == 3
        assert len(data1["items"]) == 3
        assert mock_reader.get_users.call_count == 2

        # Comprobación CRÍTICA: Ningún elemento expone user_email (§7.3 y E4-P5)
        for item in data1["items"]:
            assert "user_email" not in item
            assert "email" not in item
            assert "user_id" in item
            assert "user_name" in item
            assert "reviews_count" in item

        # Segunda llamada: debe usar caché y NO llamar a mock_reader
        resp2 = client.get("/users")
        assert resp2.status_code == status.HTTP_200_OK
        assert mock_reader.get_users.call_count == 2  # No se incrementó

    finally:
        app.dependency_overrides.clear()


def test_get_users_search_filter():
    mock_reader = MagicMock()
    mock_reader.get_users.side_effect = [MOCK_USERS_RAW_PAGE1, MOCK_USERS_RAW_PAGE2]

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        # Búsqueda por prefijo de user_id
        resp_id = client.get("/users?q=usr_00")
        assert resp_id.status_code == status.HTTP_200_OK
        data_id = resp_id.json()
        assert data_id["total"] == 3

        # Búsqueda por nombre (Alice)
        resp_name = client.get("/users?q=alice")
        assert resp_name.status_code == status.HTTP_200_OK
        data_name = resp_name.json()
        assert data_name["total"] == 1
        assert data_name["items"][0]["user_id"] == "usr_0001"

        # Búsqueda que NO debe encontrar por email
        resp_email = client.get("/users?q=secret.com")
        assert resp_email.status_code == status.HTTP_200_OK
        assert resp_email.json()["total"] == 0

    finally:
        app.dependency_overrides.clear()


def test_get_users_pagination():
    mock_reader = MagicMock()
    mock_reader.get_users.side_effect = [MOCK_USERS_RAW_PAGE1, MOCK_USERS_RAW_PAGE2]

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users?page=2&page_size=1")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["total"] == 3
        assert data["page"] == 2
        assert data["page_size"] == 1
        assert data["total_pages"] == 3
        assert len(data["items"]) == 1
        assert data["items"][0]["user_id"] == "usr_0002"

    finally:
        app.dependency_overrides.clear()


def test_get_user_by_id_cached():
    mock_reader = MagicMock()
    mock_reader.get_users.side_effect = [MOCK_USERS_RAW_PAGE1, MOCK_USERS_RAW_PAGE2]

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        # Cargar caché primero
        client.get("/users")

        # Buscar usuario en caché
        resp = client.get("/users/usr_0002")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["user_id"] == "usr_0002"
        assert data["user_name"] == "Bob Builder"
        assert "user_email" not in data

    finally:
        app.dependency_overrides.clear()


def test_get_user_by_id_direct_lookup():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {
        "user_id": "usr_0099",
        "user_name": "Direct User",
        "user_email": "direct@example.com",
        "reviews_count": 2,
    }

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0099")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["user_id"] == "usr_0099"
        assert data["user_name"] == "Direct User"
        assert "user_email" not in data
        mock_reader.get_user_by_id.assert_called_once_with("usr_0099")

    finally:
        app.dependency_overrides.clear()


def test_get_user_by_id_not_found():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = None

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_nonexistent")
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        assert "no encontrado" in resp.json()["detail"]

    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Tests de Historial de Reseñas de Usuario
# ---------------------------------------------------------------------------
def test_get_user_reviews_success():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {
        "user_id": "usr_0001",
        "user_name": "Alice Wonderland",
    }
    mock_reader.get_reviews_by_user.return_value = {
        "items": [
            {
                "id": "rev_001",
                "movie_id": "mov_001",
                "user_id": "usr_0001",
                "user_name": "Alice Wonderland",
                "user_email": "alice@secret.com",
                "rating": 5,
                "comment": "Una obra maestra absoluta",
                "date": "2024-01-15T12:00:00Z",
            },
            {
                "id": "rev_002",
                "movie_id": "mov_002",
                "user_id": "usr_0001",
                "user_name": "Alice Wonderland",
                "user_email": "alice@secret.com",
                "rating": 4,
                "comment": "Muy entretenida",
                "date": "2024-02-10T14:30:00Z",
            },
        ],
        "total": 2,
        "page": 1,
        "page_size": 50,
        "total_pages": 1,
    }
    mock_reader.get_movies_batch.return_value = []

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0001/reviews")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["total"] == 2
        assert len(data["items"]) == 2

        # Comprobación de que no se expone email en las reseñas
        for review in data["items"]:
            assert "user_email" not in review
            assert "email" not in review
            assert review["user_id"] == "usr_0001"
            assert review["rating"] in [4, 5]

    finally:
        app.dependency_overrides.clear()


def test_get_user_reviews_user_not_found():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = None

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_9999/reviews")
        assert resp.status_code == status.HTTP_404_NOT_FOUND
        assert "no encontrado" in resp.json()["detail"]

    finally:
        app.dependency_overrides.clear()


def test_reader_error_handling_timeout():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.side_effect = DataReaderClientError(
        "Connection timed out", status_code=504
    )

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0001")
        assert resp.status_code == status.HTTP_504_GATEWAY_TIMEOUT
        assert "Tiempo de espera agotado" in resp.json()["detail"]

    finally:
        app.dependency_overrides.clear()


def test_get_user_reviews_with_movie_titles():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001", "user_name": "Alice"}
    mock_reader.get_reviews_by_user.return_value = {
        "items": [
            {"id": "r1", "movie_id": "m1", "user_id": "usr_0001", "rating": 5},
            {"id": "r2", "movie_id": "m2", "user_id": "usr_0001", "rating": 4},
        ],
        "total": 2,
        "page": 1,
        "page_size": 50,
        "total_pages": 1,
    }
    mock_reader.get_movies_batch.return_value = [
        {"id": "m1", "title": "The Matrix"},
        {"id": "m2", "title": "Inception"},
    ]

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0001/reviews")
        assert resp.status_code == status.HTTP_200_OK
        items = resp.json()["items"]
        assert items[0]["movie_title"] == "The Matrix"
        assert items[1]["movie_title"] == "Inception"
        mock_reader.get_movies_batch.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_get_user_reviews_movie_missing_from_batch():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_reviews_by_user.return_value = {
        "items": [
            {"id": "r1", "movie_id": "orphan_movie", "user_id": "usr_0001", "rating": 3},
        ],
        "total": 1,
        "page": 1,
        "page_size": 50,
        "total_pages": 1,
    }
    mock_reader.get_movies_batch.return_value = []

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0001/reviews")
        assert resp.status_code == status.HTTP_200_OK
        items = resp.json()["items"]
        assert items[0]["movie_title"] is None
    finally:
        app.dependency_overrides.clear()


def test_get_user_reviews_batch_failure_graceful_degradation():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_reviews_by_user.return_value = {
        "items": [
            {"id": "r1", "movie_id": "m1", "user_id": "usr_0001", "rating": 5},
        ],
        "total": 1,
        "page": 1,
        "page_size": 50,
        "total_pages": 1,
    }
    mock_reader.get_movies_batch.side_effect = DataReaderClientError(
        "Reader down", status_code=500
    )

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0001/reviews")
        assert resp.status_code == status.HTTP_200_OK
        items = resp.json()["items"]
        assert items[0]["movie_title"] is None
    finally:
        app.dependency_overrides.clear()


def test_get_user_reviews_empty_page_no_batch_call():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_reviews_by_user.return_value = {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 50,
        "total_pages": 0,
    }

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0001/reviews")
        assert resp.status_code == status.HTTP_200_OK
        assert resp.json()["items"] == []
        mock_reader.get_movies_batch.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_get_user_reviews_titles_stripped():
    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_reviews_by_user.return_value = {
        "items": [
            {"id": "r1", "movie_id": "m1", "user_id": "usr_0001"},
            {"id": "r2", "movie_id": "m2", "user_id": "usr_0001"},
        ],
        "total": 2,
        "page": 1,
        "page_size": 50,
        "total_pages": 1,
    }
    mock_reader.get_movies_batch.return_value = [
        {"id": "m1", "title": "   The Masked Saint   \n"},
        {"id": "m2", "title": "    "},
    ]

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        resp = client.get("/users/usr_0001/reviews")
        assert resp.status_code == status.HTTP_200_OK
        items = resp.json()["items"]
        assert items[0]["movie_title"] == "The Masked Saint"
        assert items[1]["movie_title"] is None
    finally:
        app.dependency_overrides.clear()
