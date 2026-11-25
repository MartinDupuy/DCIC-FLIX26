from unittest.mock import MagicMock, patch

from fastapi import status
from fastapi.testclient import TestClient
from flix_common.client import DataReaderClientError
from flix_common.contracts.data_reader import (
    MovieSummary,
    OffsetPage,
    ReviewItem,
)
from main import app, get_reader_client

client = TestClient(app)


def test_root():
    response = client.get("/")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["service"] == "catalog-service"
    assert data["status"] == "running"


@patch("main.get_reader_token")
@patch("main.check_reader")
def test_health_healthy(mock_check_reader, mock_get_token):
    mock_get_token.return_value = "dummy-token"
    mock_check_reader.return_value = {
        "status": "reachable",
        "reader_status": "healthy",
        "url": "http://data-reader:8000",
    }

    response = client.get("/health")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "catalog-service"
    assert data["details"]["token_configured"] is True
    assert data["details"]["data_reader"]["status"] == "reachable"


@patch("main.get_reader_token")
@patch("main.check_reader")
def test_health_reader_unreachable_non_cascading(mock_check_reader, mock_get_token):
    """Un corte de data-reader no debe degradar el health del catálogo a 503."""
    mock_get_token.return_value = "dummy-token"
    mock_check_reader.return_value = {
        "status": "unreachable",
        "url": "http://data-reader:8000",
        "error": "Connection refused",
    }

    response = client.get("/health")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["status"] == "healthy"
    assert data["details"]["token_configured"] is True
    assert data["details"]["data_reader"]["status"] == "unreachable"


@patch("main.get_reader_token")
@patch("main.check_reader")
def test_health_missing_token_unhealthy(mock_check_reader, mock_get_token):
    """Si no hay token configurado, el catálogo se reporta unhealthy (503)."""
    mock_get_token.return_value = None
    mock_check_reader.return_value = {
        "status": "reachable",
        "reader_status": "healthy",
        "url": "http://data-reader:8000",
    }

    response = client.get("/health")
    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    data = response.json()
    assert data["status"] == "unhealthy"
    assert data["details"]["token_configured"] is False


def test_list_movies_success():
    mock_reader = MagicMock()
    mock_page = OffsetPage[MovieSummary](
        items=[
            MovieSummary(
                id="573a1390f29313caabcd4135",
                title="The Matrix",
                year=1999,
                genres=["Action", "Sci-Fi"],
                poster="http://image.url",
                runtime=136,
            )
        ],
        total=1,
        page=1,
        page_size=24,
    )
    mock_reader.list_movies.return_value = mock_page

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies?genre=Action&title_search=Matrix&page=1&page_size=24")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total"] == 1
        assert data["page"] == 1
        assert data["page_size"] == 24
        assert data["total_pages"] == 1
        assert len(data["items"]) == 1
        assert data["items"][0]["title"] == "The Matrix"
        mock_reader.list_movies.assert_called_once_with(
            genre="Action",
            title_search="Matrix",
            media_type=None,
            page=1,
            page_size=24,
        )
    finally:
        app.dependency_overrides.clear()


def test_list_movies_with_media_type():
    mock_reader = MagicMock()
    mock_page = OffsetPage[MovieSummary](
        items=[],
        total=0,
        page=1,
        page_size=24,
    )
    mock_reader.list_movies.return_value = mock_page

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies?media_type=series")
        assert response.status_code == status.HTTP_200_OK
        mock_reader.list_movies.assert_called_once_with(
            genre=None,
            title_search=None,
            media_type="series",
            page=1,
            page_size=24,
        )

        res_invalid = client.get("/movies?media_type=invalid")
        assert res_invalid.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    finally:
        app.dependency_overrides.clear()


def test_list_movies_validation_limits():
    res = client.get("/movies?page_size=49")
    assert res.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    res = client.get("/movies?page_size=0")
    assert res.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    res = client.get(f"/movies?title_search={'a' * 101}")
    assert res.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_get_movie_detail_success():
    mock_reader = MagicMock()
    mock_reader.get_movie_by_id.return_value = {
        "_id": "573a1390f29313caabcd4135",
        "id": "573a1390f29313caabcd4135",
        "title": "The Matrix",
        "year": 1999,
        "genres": ["Action", "Sci-Fi"],
        "plot": "A computer hacker learns about the true nature of reality...",
        "fullplot": "Detailed plot...",
        "directors": ["Lana Wachowski", "Lilly Wachowski"],
        "cast": ["Keanu Reeves", "Laurence Fishburne"],
    }

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies/573a1390f29313caabcd4135")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["id"] == "573a1390f29313caabcd4135"
        assert data["title"] == "The Matrix"
        assert data["plot"] is not None
        mock_reader.get_movie_by_id.assert_called_once_with("573a1390f29313caabcd4135")
    finally:
        app.dependency_overrides.clear()


def test_get_movie_detail_not_found():
    mock_reader = MagicMock()
    mock_reader.get_movie_by_id.return_value = None

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies/nonexistent_id")
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert "no encontrada" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_get_movie_reviews_success_and_email_omitted():
    mock_reader = MagicMock()
    mock_reader.get_movie_by_id.return_value = {
        "id": "573a1390f29313caabcd4135",
        "title": "The Matrix",
    }
    mock_page = OffsetPage[ReviewItem](
        items=[
            ReviewItem(
                id="rev-1",
                movie_id="573a1390f29313caabcd4135",
                user_id="user-1",
                user_name="John Doe",
                user_email="confidential@example.com",
                rating=9,
                comment="Masterpiece",
                date="2020-01-01",
            )
        ],
        total=1,
        page=1,
        page_size=10,
    )
    mock_reader.list_reviews_by_movie.return_value = mock_page

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies/573a1390f29313caabcd4135/reviews?page=1&page_size=10")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total"] == 1
        assert len(data["items"]) == 1
        item = data["items"][0]
        assert item["id"] == "rev-1"
        assert item["user_name"] == "John Doe"
        assert item["rating"] == 9
        assert "user_email" not in item
    finally:
        app.dependency_overrides.clear()


def test_get_movie_reviews_movie_not_found():
    mock_reader = MagicMock()
    mock_reader.get_movie_by_id.return_value = None

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies/nonexistent/reviews")
        assert response.status_code == status.HTTP_404_NOT_FOUND
        assert "no encontrada" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_get_movie_reviews_validation_limits():
    res = client.get("/movies/573a1390f29313caabcd4135/reviews?page_size=51")
    assert res.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY

    res = client.get("/movies/573a1390f29313caabcd4135/reviews?sort_by=invalido")
    assert res.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY


def test_get_genres_success():
    mock_reader = MagicMock()
    mock_reader.get_genres.return_value = ["Action", "Comedy", "Drama"]

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/genres")
        assert response.status_code == status.HTTP_200_OK
        assert response.json() == ["Action", "Comedy", "Drama"]
    finally:
        app.dependency_overrides.clear()


def test_error_handling_timeout_504():
    mock_reader = MagicMock()
    mock_reader.list_movies.side_effect = DataReaderClientError(
        "Fallo de conexión hacia data-reader: timed out"
    )

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies")
        assert response.status_code == status.HTTP_504_GATEWAY_TIMEOUT
        assert "agotado" in response.json()["detail"].lower()
    finally:
        app.dependency_overrides.clear()


def test_error_handling_connection_502():
    mock_reader = MagicMock()
    mock_reader.list_movies.side_effect = DataReaderClientError(
        "Fallo de conexión hacia data-reader: [Errno 111] Connection refused"
    )

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/movies")
        assert response.status_code == status.HTTP_502_BAD_GATEWAY
        assert "Error al consultar data-reader" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_get_system_status():
    response = client.get("/status")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert "phase" in data
    assert "progress" in data
    assert "curation_completed" in data
    assert "recommender_ready" in data
    assert "detail" in data
    assert "updated_at" in data
    assert data["phase"] in ("cleaning", "indexing", "ready")
    assert 0 <= data["progress"] <= 100


def test_get_audit_summary():
    mock_reader = MagicMock()
    mock_reader.get_audit_summary.return_value = {
        "total_anomalies": 100,
        "by_type": {"invalid_year": 60, "imputed_rating": 40},
        "by_entity": {"movie": 60, "review": 40},
        "unresolvable_reviews_count": 0,
        "breakdown": [
            {
                "anomaly_type": "invalid_year",
                "entity_type": "movie",
                "imputation_method": None,
                "count": 60,
            },
            {
                "anomaly_type": "imputed_rating",
                "entity_type": "review",
                "imputation_method": "llm",
                "count": 40,
            },
        ],
    }

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/audit/summary")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["total_anomalies"] == 100
        assert len(data["breakdown"]) == 2
        assert data["breakdown"][1]["imputation_method"] == "llm"
    finally:
        app.dependency_overrides.clear()


def test_get_audit_details_sanitizes_emails():
    mock_reader = MagicMock()
    mock_reader._request.return_value = {
        "items": [
            {
                "entry_id": "aud_1",
                "anomaly_type": "duplicate_review",
                "entity_type": "review",
                "entity_id": "rev_99",
                "description": "Voto duplicado",
                "before": {
                    "rating": 3,
                    "user_email": "victim@domain.com",
                    "email": "backup@domain.com",
                },
                "after": {
                    "canonical_id": "rev_98",
                    "nested": {"user_email": "leaked@domain.com"},
                },
            }
        ],
        "next_cursor": "cur_next",
        "has_more": True,
        "total": 1,
    }

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    try:
        response = client.get("/audit/details?anomaly_type=duplicate_review")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert len(data["items"]) == 1
        item = data["items"][0]
        # Verificar sanitización estricta de correos
        assert "user_email" not in item["before"]
        assert "email" not in item["before"]
        assert item["before"]["rating"] == 3
        assert "user_email" not in item["after"]["nested"]
        assert data["next_cursor"] == "cur_next"
        assert data["has_more"] is True
    finally:
        app.dependency_overrides.clear()


def test_simulate_cold_start_removed_404():
    """El endpoint /dev/simulate-cold-start fue removido y responde 404."""
    response = client.post("/dev/simulate-cold-start")
    assert response.status_code == status.HTTP_404_NOT_FOUND

