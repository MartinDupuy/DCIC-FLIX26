from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from flix_common.client import DataReaderClientError
from flix_common.contracts.data_reader import MovieSummary, OffsetPage
from main import format_candidate, get_candidates, normalize_title_query


def test_normalize_title_query():
    assert normalize_title_query(None) is None
    assert normalize_title_query("") is None
    assert normalize_title_query("   ") is None
    assert normalize_title_query("  Inception  ") == "Inception"
    assert normalize_title_query('"Interstellar"') == "Interstellar"
    assert normalize_title_query("'The Matrix'") == "The Matrix"
    assert normalize_title_query("  Blade   Runner  2049  ") == "Blade Runner 2049"


def test_format_candidate_clean_and_dirty_data():
    # Caso 1: Datos limpios
    m1 = MovieSummary(
        id="573a13c5f29313caabd6ee61",
        title="Inception",
        year=2010,
        genres=["Action", "Sci-Fi"],
        imdb_rating=8.8,
        plot="A thief who steals corporate secrets through dream-sharing technology.",
        poster="http://example.com/poster.jpg",
    )
    c1 = format_candidate(m1)
    assert c1.id == "573a13c5f29313caabd6ee61"
    assert c1.title == "Inception"
    assert c1.year == 2010
    assert c1.genres == ["Action", "Sci-Fi"]
    assert c1.imdb_rating == 8.8
    assert c1.poster == "http://example.com/poster.jpg"
    assert "dream-sharing" in (c1.overview or "")

    # Caso 2: Datos crudos / sucios (año string, géneros separados por coma, plot > 300 chars)
    long_plot = "X" * 500
    m2 = MovieSummary(
        id="m_dirty",
        title=None,
        year="1999-2000",
        genres="Sci-Fi, Action",
        imdb_rating="8.5",
        plot=long_plot,
    )
    c2 = format_candidate(m2)
    assert c2.id == "m_dirty"
    assert c2.title == "Sin título"
    assert c2.year == 1999
    assert c2.genres == ["Sci-Fi", "Action"]
    assert c2.imdb_rating == 8.5
    assert len(c2.overview or "") == 300


def test_get_candidates_function_success():
    mock_items = [
        MovieSummary(
            id="m1",
            title="The Matrix",
            year=1999,
            genres=["Action", "Sci-Fi"],
            imdb_rating=8.7,
            plot="A computer hacker learns about the true nature of reality.",
        ),
        MovieSummary(
            id="m2",
            title="Terminator 2",
            year=1991,
            genres=["Action", "Sci-Fi"],
            imdb_rating=8.5,
            plot="A cyborg is sent from the future to protect a boy.",
        ),
    ]

    mock_client = MagicMock()
    mock_client.list_movies.return_value = OffsetPage[MovieSummary](
        items=mock_items, total=2, page=1, page_size=30
    )

    data = get_candidates(
        client=mock_client,
        genre="Sci-Fi",
        year_from=1990,
        year_to=1999,
        min_rating=8.0,
        sort_by="imdb_rating",
        title_search=None,
        limit=30,
    )

    assert len(data) == 2
    assert data[0].title == "The Matrix"
    assert data[0].year == 1999
    assert data[0].imdb_rating == 8.7
    assert data[1].title == "Terminator 2"

    mock_client.list_movies.assert_called_once_with(
        genre="Sci-Fi",
        title_search=None,
        year_min=1990,
        year_max=1999,
        min_rating=8.0,
        sort_by="imdb_rating",
        page=1,
        page_size=30,
    )


def test_get_candidates_title_search_normalization():
    mock_client = MagicMock()
    mock_client.list_movies.return_value = OffsetPage[MovieSummary](
        items=[], total=0, page=1, page_size=30
    )

    get_candidates(
        client=mock_client,
        genre=None,
        year_from=None,
        year_to=None,
        min_rating=None,
        sort_by="imdb_rating",
        title_search='"Inception"',
        limit=30,
    )

    mock_client.list_movies.assert_called_once_with(
        genre=None,
        title_search="Inception",
        year_min=None,
        year_max=None,
        min_rating=None,
        sort_by="imdb_rating",
        page=1,
        page_size=30,
    )


def test_get_candidates_reader_error():
    mock_client = MagicMock()
    mock_client.list_movies.side_effect = DataReaderClientError("Timeout", status_code=504)

    with pytest.raises(HTTPException) as exc_info:
        get_candidates(
            client=mock_client,
            genre=None,
            year_from=None,
            year_to=None,
            min_rating=None,
            sort_by="imdb_rating",
            title_search=None,
            limit=30,
        )
    assert exc_info.value.status_code == 504
