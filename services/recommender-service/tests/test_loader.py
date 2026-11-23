from typing import Any
from unittest.mock import MagicMock

import pytest
from flix_common.client import DataReaderClientError
from flix_common.contracts.data_reader import PaginationParams
from loader import DataLoader


class FakeReaderClient:
    """Mock del cliente data-reader que simula paginación por offset y cursor."""

    def __init__(
        self,
        movies_pages: list[list[dict[str, Any]]],
        reviews_pages: list[list[dict[str, Any]]],
    ) -> None:
        self.movies_pages = movies_pages
        self.reviews_pages = reviews_pages
        self.movies_calls = 0
        self.reviews_calls = 0

    def get_movies(self, pagination: PaginationParams | None = None) -> dict[str, Any]:
        page = pagination.page if pagination else 1
        self.movies_calls += 1
        idx = page - 1
        if 0 <= idx < len(self.movies_pages):
            return {"items": self.movies_pages[idx]}
        return {"items": []}

    def _request(
        self,
        method: str,
        path: str,
        query_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if path == "/reviews":
            self.reviews_calls += 1
            after = (query_params or {}).get("after")
            idx = int(after) if after else 0
            if idx < len(self.reviews_pages):
                items = self.reviews_pages[idx]
                next_cursor = str(idx + 1) if idx + 1 < len(self.reviews_pages) else None
                return {"items": items, "next_cursor": next_cursor}
            return {"items": [], "next_cursor": None}
        return {}


def test_loader_pagination_complete() -> None:
    movies_data = [
        [{"id": "m1", "title": "Movie 1"}, {"id": "m2", "title": "Movie 2"}],
        [{"id": "m3", "title": "Movie 3"}],
    ]
    reviews_data = [
        [{"id": "r1", "movie_id": "m1", "user_id": "u1", "rating": 5}],
        [{"id": "r2", "movie_id": "m2", "user_id": "u1", "rating": 4}],
    ]
    fake_client = FakeReaderClient(movies_pages=movies_data, reviews_pages=reviews_data)
    loader = DataLoader(client=fake_client, page_size=2)

    movies, reviews = loader.load_all()

    assert len(movies) == 3
    assert [m.id for m in movies] == ["m1", "m2", "m3"]
    assert len(reviews) == 2
    assert [r.id for r in reviews] == ["r1", "r2"]
    assert fake_client.movies_calls == 2
    assert fake_client.reviews_calls == 2


def test_loader_retry_on_transient_failure() -> None:
    call_count = 0

    def flaky_get_movies(pagination: Any = None) -> list[dict[str, Any]]:
        nonlocal call_count
        call_count += 1
        if call_count < 2:
            raise DataReaderClientError("Error de conexión transitorio", status_code=503)
        return [{"id": "m1", "title": "Recovered Movie"}]

    mock_client = MagicMock()
    mock_client.get_movies.side_effect = flaky_get_movies
    mock_client._request.return_value = {"items": [], "next_cursor": None}

    loader = DataLoader(client=mock_client, page_size=10, max_retries=3, retry_delay=0.01)
    movies = loader.load_movies()

    assert len(movies) == 1
    assert movies[0].id == "m1"
    assert call_count == 2


def test_loader_raises_on_persistent_failure() -> None:
    mock_client = MagicMock()
    mock_client.get_movies.side_effect = DataReaderClientError("Fallo crítico", status_code=500)

    loader = DataLoader(client=mock_client, page_size=10, max_retries=2, retry_delay=0.01)

    with pytest.raises(RuntimeError) as exc_info:
        loader.load_movies()

    assert "Fallo persistente tras 2 intentos" in str(exc_info.value)
