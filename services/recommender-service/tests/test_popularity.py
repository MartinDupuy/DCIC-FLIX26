import numpy as np
import pytest
from domain import Movie
from popularity import PopularityIndex, clean_rating, clean_votes


def test_clean_rating_and_votes_normalization() -> None:
    # Ratings válidos
    assert clean_rating(8.5) == 8.5
    assert clean_rating("7.2") == 7.2
    # Rating fuera de escala 0-100 normalizado a 0-10
    assert clean_rating(65.0) == 6.5
    assert clean_rating("78.0") == 7.8
    # Ratings inválidos o fuera de rango
    assert clean_rating(-1.0) is None
    assert clean_rating(150.0) is None
    assert clean_rating("N/A") is None
    assert clean_rating(None) is None

    # Votos
    assert clean_votes(100) == 100
    assert clean_votes("1,500") == 1500
    assert clean_votes(" 250 ") == 250
    assert clean_votes(-5) == 0
    assert clean_votes("invalid") == 0
    assert clean_votes(None) == 0


def test_popularity_index_formula_and_c_m_computation() -> None:
    movies = [
        Movie(id="m1", title="A", imdb_rating=8.0, imdb_votes=100),
        Movie(id="m2", title="B", imdb_rating=6.0, imdb_votes=100),
        Movie(id="m3", title="C", imdb_rating=7.0, imdb_votes=100),
    ]

    # C = (8 + 6 + 7) / 3 = 7.0
    # min_votes fijo en m = 50
    pop_index = PopularityIndex(movies, min_votes=50.0)

    assert np.isclose(pop_index.c, 7.0, atol=1e-5)
    assert np.isclose(pop_index.m, 50.0, atol=1e-5)

    # WR_m1 = (100 / (100 + 50)) * 8.0 + (50 / (100 + 50)) * 7.0 = (800 + 350) / 150 = 7.6667
    expected_wr_m1 = (100 / 150) * 8.0 + (50 / 150) * 7.0
    assert np.isclose(pop_index.get_score("m1"), expected_wr_m1, atol=1e-4)

    # WR_m2 = (100 / 150) * 6.0 + (50 / 150) * 7.0 = 6.3333
    expected_wr_m2 = (100 / 150) * 6.0 + (50 / 150) * 7.0
    assert np.isclose(pop_index.get_score("m2"), expected_wr_m2, atol=1e-4)

    # WR_m3 = (100 / 150) * 7.0 + (50 / 150) * 7.0 = 7.0
    assert np.isclose(pop_index.get_score("m3"), 7.0, atol=1e-4)

    # Orden: m1 > m3 > m2
    top = pop_index.get_top_popular(limit=3)
    assert [mid for mid, _ in top] == ["m1", "m3", "m2"]


def test_few_votes_high_rating_penalized_against_popular_masterpiece() -> None:
    """Verifica que películas con pocos votos y rating alto no superen a clásicos masivos."""
    movies = [
        # Película desconocida con 1 solo voto de 10.0
        Movie(id="obscure", title="Obscure Short Film", imdb_rating=10.0, imdb_votes=1),
        # Película consagrada con rating 8.5 y 100,000 votos
        Movie(id="blockbuster", title="Classic Masterpiece", imdb_rating=8.5, imdb_votes=100000),
        # Película promedio con votos moderados
        Movie(id="average", title="Average Film", imdb_rating=6.5, imdb_votes=5000),
    ]

    # min_votes = 100
    pop_index = PopularityIndex(movies, min_votes=100.0)

    # El clásico masivo debe liderar holgadamente
    top = pop_index.get_top_popular(limit=3)
    assert top[0][0] == "blockbuster"
    assert top[0][1] > top[1][1]
    # La película con 1 voto debe quedar arrastrada hacia la media C
    assert pop_index.get_score("obscure") < pop_index.get_score("blockbuster")


def test_popularity_tie_breaking() -> None:
    movies = [
        # Mismo WR (mismo rating y mismos votos), se desempata por ID alfanumérico
        Movie(id="b_movie", title="Movie B", imdb_rating=7.5, imdb_votes=500),
        Movie(id="a_movie", title="Movie A", imdb_rating=7.5, imdb_votes=500),
        # Mismo WR pero menos votos: debe quedar detrás
        Movie(id="c_movie", title="Movie C", imdb_rating=7.5, imdb_votes=200),
    ]

    pop_index = PopularityIndex(movies, min_votes=100.0)
    top = pop_index.get_top_popular(limit=3)

    assert top[0][0] == "a_movie"
    assert top[1][0] == "b_movie"
    assert top[2][0] == "c_movie"


def test_missing_data_and_exclusion() -> None:
    movies = [
        # Película sin rating ni votos
        Movie(id="m_empty", title="No Rating or Votes"),
        # Película con solo votos
        Movie(id="m_only_votes", title="Only Votes", imdb_votes=200),
        # Película con solo rating
        Movie(id="m_only_rating", title="Only Rating", imdb_rating=8.0),
        # Película completa
        Movie(id="m_complete", title="Complete", imdb_rating=8.5, imdb_votes=1000),
    ]

    pop_index = PopularityIndex(movies, min_votes=50.0)

    # No debe arrojar errores en cálculo de score
    assert pop_index.get_score("m_empty") == pytest.approx(pop_index.c, abs=1e-3)
    assert pop_index.get_score("non_existent") == 0.0

    # Exclusión de películas ya vistas
    top_excluded = pop_index.get_top_popular(limit=5, exclude_ids={"m_complete"})
    top_ids = [mid for mid, _ in top_excluded]
    assert "m_complete" not in top_ids

    # Enriquecimiento de resultados
    rich = pop_index.get_top_popular_movies(limit=2)
    assert len(rich) == 2
    assert rich[0]["strategy"] == "popular"
    assert isinstance(rich[0]["movie"], Movie)


def test_empty_catalog() -> None:
    empty_index = PopularityIndex([])
    assert empty_index.c == 0.0
    assert empty_index.m == 0.0
    assert empty_index.get_top_popular() == []
    assert empty_index.get_top_popular_movies() == []
