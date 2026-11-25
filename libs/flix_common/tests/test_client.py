import json
from io import BytesIO
from unittest.mock import MagicMock
from urllib.error import HTTPError, URLError

import pytest
from flix_common.client import (
    DataReaderClient,
    DataReaderClientError,
    DataWriterClient,
    DataWriterClientError,
)
from flix_common.contracts.audit import AnomalyType, AuditEntry, CurationState
from flix_common.contracts.data_reader import (
    MovieSummary,
    OffsetPage,
    ReviewItem,
    ReviewsBatchParams,
)
from flix_common.contracts.data_writer import (
    BulkUpdateMovieItem,
    BulkUpdateMoviesParams,
    MovieRepointMapping,
    MovieUpdateFields,
    RepointReviewsParams,
)


def _make_http_response(status: int, body_dict: dict | list | None):
    body_bytes = json.dumps(body_dict).encode("utf-8") if body_dict is not None else b""
    mock_resp = MagicMock()
    mock_resp.read.return_value = body_bytes
    mock_resp.status = status
    mock_resp.__enter__.return_value = mock_resp
    return mock_resp


# ---------------------------------------------------------------------------
# DataReaderClient Tests
# ---------------------------------------------------------------------------
def test_reader_client_headers_without_token(monkeypatch):
    captured_req = None

    def fake_urlopen(req, timeout):
        nonlocal captured_req
        captured_req = req
        return _make_http_response(200, {"count": 10})

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000")
    count = client.count_movies()
    assert count == 10
    assert "Authorization" not in captured_req.headers


def test_reader_client_headers_with_token(monkeypatch):
    captured_req = None

    def fake_urlopen(req, timeout):
        nonlocal captured_req
        captured_req = req
        return _make_http_response(200, [{"_id": "1", "title": "Test"}])

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000", token="secret_cat")
    movies = client.get_movies()
    assert len(movies) == 1
    assert captured_req.headers["Authorization"] == "Bearer secret_cat"


def test_reader_client_get_movie_404_returns_none(monkeypatch):
    def fake_urlopen(req, timeout):
        raise HTTPError(
            url=req.full_url,
            code=404,
            msg="Not Found",
            hdrs={},
            fp=BytesIO(b'{"detail": "Movie not found"}'),
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000")
    assert client.get_movie_by_id("nonexistent") is None


def test_reader_client_server_error_raises_exception(monkeypatch):
    def fake_urlopen(req, timeout):
        raise HTTPError(
            url=req.full_url,
            code=500,
            msg="Internal Error",
            hdrs={},
            fp=BytesIO(b'{"detail": "Mongo down"}'),
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000")
    with pytest.raises(DataReaderClientError) as exc_info:
        client.get_genres()
    assert exc_info.value.status_code == 500
    assert "Error HTTP 500" in str(exc_info.value)


def test_reader_client_network_error_raises_exception(monkeypatch):
    def fake_urlopen(req, timeout):
        raise URLError(reason="Connection refused")

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000")
    with pytest.raises(DataReaderClientError) as exc_info:
        client.get_users()
    assert "Fallo de conexión" in str(exc_info.value)


def test_reader_client_get_users_with_query(monkeypatch):
    captured_req = None

    def fake_urlopen(req, timeout):
        nonlocal captured_req
        captured_req = req
        return _make_http_response(
            200,
            {
                "items": [{"user_id": "usr_0001"}],
                "total": 1,
                "page": 1,
                "page_size": 50,
            },
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000", token="secret")
    users = client.get_users(q="usr_00")
    assert isinstance(users, dict)
    assert len(users.get("items", [])) == 1
    assert "q=usr_00" in captured_req.full_url


def test_reader_client_page_returning_methods(monkeypatch):
    def fake_urlopen(req, timeout):
        return _make_http_response(200, {"items": [{"id": "item_1"}], "total": 1})

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000", token="secret")
    reviews_movie = client.get_reviews_by_movie("mov_1")
    assert isinstance(reviews_movie, dict)
    assert reviews_movie["items"][0]["id"] == "item_1"

    reviews_user = client.get_reviews_by_user("usr_1")
    assert isinstance(reviews_user, dict)
    assert reviews_user["items"][0]["id"] == "item_1"

    reviews_batch = client.get_reviews_batch(ReviewsBatchParams(limit=10))
    assert isinstance(reviews_batch, dict)
    assert reviews_batch["items"][0]["id"] == "item_1"

    audit_details = client.get_audit_details()
    assert isinstance(audit_details, dict)
    assert audit_details["items"][0]["id"] == "item_1"


def test_reader_client_list_movies(monkeypatch):
    captured_req = None

    def fake_urlopen(req, timeout):
        nonlocal captured_req
        captured_req = req
        return _make_http_response(
            200,
            {
                "items": [
                    {
                        "id": "mov_1",
                        "title": "Test Movie",
                        "year": 2020,
                        "genres": ["Drama"],
                        "poster": "http://img.jpg",
                    }
                ],
                "total": 100,
                "page": 2,
                "page_size": 24,
            },
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000", token="secret")
    res = client.list_movies(genre="Drama", title_search="Test", page=2, page_size=24)
    assert isinstance(res, OffsetPage)
    assert res.total == 100
    assert res.page == 2
    assert res.page_size == 24
    assert len(res.items) == 1
    assert isinstance(res.items[0], MovieSummary)
    assert res.items[0].id == "mov_1"
    assert "genre=Drama" in captured_req.full_url
    assert "title_search=Test" in captured_req.full_url
    assert "page=2" in captured_req.full_url
    assert "page_size=24" in captured_req.full_url
    assert "media_type" not in captured_req.full_url

    client.list_movies(media_type="series")
    assert "media_type=series" in captured_req.full_url


def test_reader_client_list_reviews_by_movie(monkeypatch):
    captured_req = None

    def fake_urlopen(req, timeout):
        nonlocal captured_req
        captured_req = req
        return _make_http_response(
            200,
            {
                "items": [
                    {
                        "id": "rev_1",
                        "movie_id": "mov_123",
                        "user_id": "usr_456",
                        "user_name": "Reviewer",
                        "rating": 5,
                        "date": "2024-01-01T00:00:00Z",
                        "comment": "Great!",
                    }
                ],
                "total": 1,
                "page": 1,
                "page_size": 10,
            },
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataReaderClient(base_url="http://reader:8000", token="secret")
    res = client.list_reviews_by_movie(
        "mov_123",
        page=1,
        page_size=10,
        sort_by="rating",
        sort_dir="asc",
    )
    assert isinstance(res, OffsetPage)
    assert res.total == 1
    assert len(res.items) == 1
    assert isinstance(res.items[0], ReviewItem)
    assert res.items[0].id == "rev_1"
    assert "/movies/mov_123/reviews" in captured_req.full_url
    assert "sort_by=rating" in captured_req.full_url
    assert "sort_dir=asc" in captured_req.full_url


# ---------------------------------------------------------------------------
# DataWriterClient Tests
# ---------------------------------------------------------------------------
def test_writer_client_headers_with_token(monkeypatch):
    captured_req = None

    def fake_urlopen(req, timeout):
        nonlocal captured_req
        captured_req = req
        return _make_http_response(200, {"status": "healthy"})

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataWriterClient(base_url="http://writer:8000", token="cleaning_secret")
    res = client.check_health()
    assert res["status"] == "healthy"
    assert captured_req.headers["Authorization"] == "Bearer cleaning_secret"


def test_writer_client_bulk_update_movies(monkeypatch):
    def fake_urlopen(req, timeout):
        return _make_http_response(
            200,
            {"matched_count": 2, "modified_count": 2, "errors": []},
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataWriterClient(base_url="http://writer:8000", token="tok")
    params = BulkUpdateMoviesParams(
        items=[
            BulkUpdateMovieItem(
                id="573a1390f29313caabcd4135",
                set=MovieUpdateFields(title="New Title"),
            )
        ]
    )
    result = client.bulk_update_movies(params)
    assert result.matched_count == 2
    assert result.modified_count == 2
    assert result.errors == []


def test_writer_client_repoint_reviews(monkeypatch):
    def fake_urlopen(req, timeout):
        return _make_http_response(
            200,
            {
                "total_mappings_processed": 1,
                "reviews_repointed_count": 3,
                "details": [
                    {
                        "old_movie_id": "573a1390f29313caabcd4135",
                        "canonical_movie_id": "573a1390f29313caabcd4136",
                        "repointed_count": 3,
                    }
                ],
            },
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataWriterClient(base_url="http://writer:8000", token="tok")
    params = RepointReviewsParams(
        mappings=[
            MovieRepointMapping(
                old_movie_id="573a1390f29313caabcd4135",
                canonical_movie_id="573a1390f29313caabcd4136",
            )
        ]
    )
    res = client.repoint_reviews(params)
    assert res.total_mappings_processed == 1
    assert res.reviews_repointed_count == 3


def test_writer_client_save_audit_batch(monkeypatch):
    def fake_urlopen(req, timeout):
        return _make_http_response(
            200,
            {"saved_count": 1, "already_present_count": 1},
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataWriterClient(base_url="http://writer:8000", token="tok")
    entry = AuditEntry(
        entity_type="movie",
        entity_id="573a1390f29313caabcd4135",
        anomaly_type=AnomalyType.DUPLICATE_MOVIE,
        description="Duplicate consolidated",
    )
    res = client.save_audit_batch([entry])
    assert res.saved_count == 1
    assert res.already_present_count == 1


def test_writer_client_update_curation_state_conflict(monkeypatch):
    def fake_urlopen(req, timeout):
        raise HTTPError(
            url=req.full_url,
            code=409,
            msg="Conflict",
            hdrs={},
            fp=BytesIO(b'{"detail": "No se puede revertir un estado de curacion"}'),
        )

    monkeypatch.setattr("flix_common.client.urlopen", fake_urlopen)

    client = DataWriterClient(base_url="http://writer:8000", token="tok")
    with pytest.raises(DataWriterClientError) as exc_info:
        client.update_curation_state(CurationState(completed=False, phase="cleaning"))
    assert exc_info.value.status_code == 409
    assert "No se puede revertir" in str(exc_info.value)
