from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from flix_common.client import DataReaderClient
from flix_common.contracts.data_reader import (
    ROUTE_AUDIT_DETAILS,
    ROUTE_AUDIT_SUMMARY,
    ROUTE_COUNT_MOVIES,
    ROUTE_COUNT_REVIEWS,
    ROUTE_GENRES,
    ROUTE_MOVIE_BY_ID,
    ROUTE_MOVIES,
    ROUTE_MOVIES_BATCH,
    ROUTE_REVIEWS,
    ROUTE_REVIEWS_BATCH,
    ROUTE_REVIEWS_BY_MOVIE,
    ROUTE_REVIEWS_BY_USER,
    ROUTE_USER_BY_ID,
    ROUTE_USERS,
    AuditDetailsParams,
    MovieFilter,
    MoviesBatchParams,
    PaginationParams,
    ReviewsBatchParams,
)
from flix_common.contracts.data_reader import (
    ROUTE_CURATION_STATE as ROUTE_READER_CURATION_STATE,
)
from flix_common.contracts.data_writer import (
    ROUTE_AUDIT,
    ROUTE_AUDIT_BATCH,
    ROUTE_DELETE_ENTITIES,
    DeleteEntitiesParams,
    UpdateMovieFieldsParams,
    UpdateReviewFieldsParams,
)
from flix_common.contracts.data_writer import (
    ROUTE_CURATION_STATE as ROUTE_WRITER_CURATION_STATE,
)
from flix_common.contracts.data_writer import (
    ROUTE_MOVIE_BY_ID as ROUTE_WRITER_MOVIE_BY_ID,
)
from flix_common.contracts.data_writer import (
    ROUTE_MOVIES as ROUTE_WRITER_MOVIES,
)
from flix_common.contracts.data_writer import (
    ROUTE_MOVIES_BATCH as ROUTE_WRITER_MOVIES_BATCH,
)
from flix_common.contracts.data_writer import (
    ROUTE_REVIEW_BY_ID as ROUTE_WRITER_REVIEW_BY_ID,
)
from flix_common.contracts.data_writer import (
    ROUTE_REVIEWS as ROUTE_WRITER_REVIEWS,
)
from flix_common.contracts.data_writer import (
    ROUTE_REVIEWS_BATCH as ROUTE_WRITER_REVIEWS_BATCH,
)


def test_data_reader_routes():
    assert ROUTE_MOVIES == "/movies"
    assert ROUTE_MOVIES_BATCH == "/movies/batch"
    assert ROUTE_COUNT_MOVIES == "/movies/count"
    assert ROUTE_MOVIE_BY_ID == "/movies/{movie_id}"
    assert ROUTE_GENRES == "/genres"
    assert ROUTE_REVIEWS == "/reviews"
    assert ROUTE_REVIEWS_BATCH == "/reviews/batch"
    assert ROUTE_COUNT_REVIEWS == "/reviews/count"
    assert ROUTE_REVIEWS_BY_MOVIE == "/movies/{movie_id}/reviews"
    assert ROUTE_REVIEWS_BY_USER == "/users/{user_id}/reviews"
    assert ROUTE_USERS == "/users"
    assert ROUTE_USER_BY_ID == "/users/{user_id}"
    assert ROUTE_READER_CURATION_STATE == "/curation-state"
    assert ROUTE_AUDIT_SUMMARY == "/audit/summary"
    assert ROUTE_AUDIT_DETAILS == "/audit/details"


def test_data_writer_routes():
    assert ROUTE_WRITER_MOVIES == "/movies"
    assert ROUTE_WRITER_MOVIES_BATCH == "/movies/batch"
    assert ROUTE_WRITER_MOVIE_BY_ID == "/movies/{movie_id}"
    assert ROUTE_WRITER_REVIEWS == "/reviews"
    assert ROUTE_WRITER_REVIEWS_BATCH == "/reviews/batch"
    assert ROUTE_WRITER_REVIEW_BY_ID == "/reviews/{review_id}"
    assert ROUTE_DELETE_ENTITIES == "/entities/delete"
    assert ROUTE_WRITER_CURATION_STATE == "/curation-state"
    assert ROUTE_AUDIT == "/audit"
    assert ROUTE_AUDIT_BATCH == "/audit/batch"


def test_pagination_params_defaults():
    p = PaginationParams()
    assert p.page == 1
    assert p.page_size == 50


def test_pagination_params_validation():
    with pytest.raises(ValidationError):
        PaginationParams(page=0)

    with pytest.raises(ValidationError):
        PaginationParams(page_size=0)

    with pytest.raises(ValidationError):
        PaginationParams(page_size=201)

    valid = PaginationParams(page=2, page_size=100)
    assert valid.page == 2
    assert valid.page_size == 100


def test_movie_filter():
    f = MovieFilter(genre="Action", title_search="Matrix", year_min=1999)
    assert f.genre == "Action"
    assert f.title_search == "Matrix"
    assert f.year_min == 1999
    assert f.year_max is None


def test_movies_batch_params():
    p = MoviesBatchParams(movie_ids=["m1", "m2"])
    assert p.movie_ids == ["m1", "m2"]

    with pytest.raises(ValidationError):
        MoviesBatchParams(movie_ids=[])


def test_reviews_batch_params():
    p = ReviewsBatchParams(page=1, page_size=20, filter={"rating": None})
    assert p.page == 1
    assert p.filter == {"rating": None}


def test_audit_details_params():
    p = AuditDetailsParams(
        page=1,
        page_size=10,
        anomaly_type="YEAR_INVALID",
        entity_type="movie",
    )
    assert p.anomaly_type == "YEAR_INVALID"
    assert p.entity_type == "movie"


def test_delete_entities_params():
    p = DeleteEntitiesParams(entity_type="movie", ids=["m1", "m2"])
    assert p.entity_type == "movie"
    assert p.ids == ["m1", "m2"]

    with pytest.raises(ValidationError):
        DeleteEntitiesParams(entity_type="movie", ids=[])


def test_update_movie_fields_params_no_path_id_duplication():
    # El id viaja en el path de la URL, por lo que no debe estar en el body
    p = UpdateMovieFieldsParams(fields={"title": "Nuevo Titulo", "year": 2024})
    assert p.fields["title"] == "Nuevo Titulo"

    with pytest.raises(ValidationError):
        UpdateMovieFieldsParams(fields={})


def test_update_review_fields_params_no_path_id_duplication():
    # El id viaja en el path de la URL, por lo que no debe estar en el body
    p = UpdateReviewFieldsParams(fields={"rating": 5})
    assert p.fields["rating"] == 5

    with pytest.raises(ValidationError):
        UpdateReviewFieldsParams(fields={})


def test_data_reader_client_instantiation():
    client = DataReaderClient(base_url="http://data-reader:8000/", timeout=5.0)
    assert client.base_url == "http://data-reader:8000"
    assert client.timeout == 5.0


@patch("flix_common.client.urlopen")
def test_data_reader_client_get_movies(mock_urlopen):
    mock_response = MagicMock()
    mock_response.read.return_value = b'[{"id": "m1", "title": "Inception"}]'
    mock_urlopen.return_value.__enter__.return_value = mock_response

    client = DataReaderClient()
    movies = client.get_movies(filter_params=MovieFilter(genre="Sci-Fi"))
    assert len(movies) == 1
    assert movies[0]["title"] == "Inception"


@patch("flix_common.client.urlopen")
def test_data_reader_client_count_movies(mock_urlopen):
    mock_response = MagicMock()
    mock_response.read.return_value = b'{"count": 42}'
    mock_urlopen.return_value.__enter__.return_value = mock_response

    client = DataReaderClient()
    count = client.count_movies()
    assert count == 42
