from typing import Any
from unittest.mock import patch

import pytest
from content_index import ContentIndex
from domain import Movie, Review
from fastapi import FastAPI
from fastapi.testclient import TestClient
from main import app
from neighbors import NeighborsIndex
from popularity import PopularityIndex
from state import RecommenderState, RecommenderStatus
from user_recommender import UserRecommenderIndex


@pytest.fixture
def test_setup() -> tuple[TestClient, RecommenderState]:
    """Crea un estado en memoria poblado y un TestClient para verificar la API."""
    movies = [
        Movie(
            id="m1",
            title="Inception",
            year=2010,
            genres=["Action", "Sci-Fi"],
            directors=["Christopher Nolan"],
            cast=["Leonardo DiCaprio"],
            poster="https://image.tmdb.org/t/p/w500/inception.jpg",
            imdb_rating=8.8,
            imdb_votes=2000000,
        ),
        Movie(
            id="m2",
            title="Interstellar",
            year=2014,
            genres=["Adventure", "Drama", "Sci-Fi"],
            directors=["Christopher Nolan"],
            cast=["Matthew McConaughey"],
            poster="https://image.tmdb.org/t/p/w500/interstellar.jpg",
            imdb_rating=8.6,
            imdb_votes=1500000,
        ),
        Movie(
            id="m3",
            title="The Dark Knight",
            year=2008,
            genres=["Action", "Crime", "Drama"],
            directors=["Christopher Nolan"],
            cast=["Christian Bale"],
            poster="https://image.tmdb.org/t/p/w500/dark_knight.jpg",
            imdb_rating=9.0,
            imdb_votes=2500000,
        ),
        Movie(
            id="m_isolated",
            title="Isolated Movie",
            year=1920,
            genres=["Silent"],
            imdb_rating=5.0,
            imdb_votes=5,
        ),
    ]

    reviews = [
        # u1: Inception 5.0, Interstellar 3.0 -> media 4.0, Inception > media
        Review(id="r1", movie_id="m1", user_id="u1", rating=5.0),
        Review(id="r2", movie_id="m2", user_id="u1", rating=3.0),
        # u_unhappy califica todo bajo -> cold start de usuario
        Review(id="r3", movie_id="m1", user_id="u_unhappy", rating=1.0),
    ]

    content_idx = ContentIndex(movies)
    neighbors_idx = NeighborsIndex(content_idx, top_k=5)
    pop_idx = PopularityIndex(movies, min_votes=10.0)
    # known_user_ids incluye u_cold_start (sin reviews)
    user_idx = UserRecommenderIndex(
        content_idx,
        pop_idx,
        reviews,
        top_n=5,
        known_user_ids={"u1", "u_unhappy", "u_cold_start"},
    )

    state = RecommenderState()
    state.movies = movies
    state.reviews = reviews
    state.content_index = content_idx
    state.neighbors_idx = neighbors_idx
    state.neighbors_index = neighbors_idx
    state.popularity_index = pop_idx
    state.user_recommender_index = user_idx
    state.status = RecommenderStatus.READY

    test_app = FastAPI()
    test_app.state.recommender_state = state
    # Incluir las rutas de la app principal
    for route in app.routes:
        test_app.routes.append(route)

    client = TestClient(test_app)
    return client, state


def test_503_when_not_ready() -> None:
    """Verifica 503 con código 'recommender_not_ready' mientras el recomendador no esté listo."""
    state = RecommenderState()
    state.status = RecommenderStatus.WAITING

    test_app = FastAPI()
    test_app.state.recommender_state = state
    for route in app.routes:
        test_app.routes.append(route)
    client = TestClient(test_app)

    # 1. Recomendaciones de usuario
    resp_u = client.get("/users/u1/recommendations")
    assert resp_u.status_code == 503
    assert resp_u.json()["detail"] == "recommender_not_ready"

    # 2. Películas similares
    resp_m = client.get("/movies/m1/similar")
    assert resp_m.status_code == 503
    assert resp_m.json()["detail"] == "recommender_not_ready"

    # 3. En estado BUILDING también debe responder 503
    state.status = RecommenderStatus.BUILDING
    resp_b = client.get("/users/u1/recommendations")
    assert resp_b.status_code == 503
    assert resp_b.json()["detail"] == "recommender_not_ready"


def test_404_for_unknown_user(test_setup: tuple[TestClient, RecommenderState]) -> None:
    """Verifica 404 para un usuario desconocido no registrado."""
    client, _ = test_setup
    resp = client.get("/users/unknown_user_999/recommendations")
    assert resp.status_code == 404
    assert "no encontrado" in resp.json()["detail"]


def test_404_for_unknown_movie(test_setup: tuple[TestClient, RecommenderState]) -> None:
    """Verifica 404 para una película desconocida no catalogada."""
    client, _ = test_setup
    resp = client.get("/movies/unknown_movie_999/similar")
    assert resp.status_code == 404
    assert "no encontrada" in resp.json()["detail"]


def test_limit_validation(test_setup: tuple[TestClient, RecommenderState]) -> None:
    """Verifica validación de parámetros limit (>=1, <=50 en users, <=30 en movies)."""
    client, _ = test_setup

    # limit <= 0
    assert client.get("/users/u1/recommendations?limit=0").status_code == 422
    assert client.get("/movies/m1/similar?limit=-5").status_code == 422

    # limit > max permitido
    assert client.get("/users/u1/recommendations?limit=100").status_code == 422
    assert client.get("/movies/m1/similar?limit=50").status_code == 422


def test_user_recommendations_content_strategy(
    test_setup: tuple[TestClient, RecommenderState],
) -> None:
    """Verifica respuesta personalizada exitosa con tarjeta embebida, score y motivo."""
    client, _ = test_setup
    resp = client.get("/users/u1/recommendations?limit=5")
    assert resp.status_code == 200

    data = resp.json()
    assert len(data) >= 1

    item = data[0]
    assert item["strategy"] == "content"
    assert item["score"] > 0.0

    # Tarjeta embebida de película
    movie = item["movie"]
    assert movie["id"] == "m3"  # The Dark Knight (no vista por u1)
    assert movie["title"] == "The Dark Knight"
    assert movie["year"] == 2008
    assert "Action" in movie["genres"]
    assert movie["poster"] == "https://image.tmdb.org/t/p/w500/dark_knight.jpg"
    assert movie["imdb_rating"] == 9.0

    # Motivo estructurado
    reason = item["reason"]
    assert reason["strategy"] == "content"
    assert reason["source_movie_id"] == "m1"
    assert reason["source_movie_title"] == "Inception"
    assert "Action" in reason["shared_genres"]
    assert "Christopher Nolan" in reason["shared_directors"]


def test_user_cold_start_strategies(
    test_setup: tuple[TestClient, RecommenderState],
) -> None:
    """Verifica que usuarios sin historial o con solo votos bajos reciban populares con motivo."""
    client, _ = test_setup

    # Caso 1: Usuario registrado sin historial previo (u_cold_start)
    resp1 = client.get("/users/u_cold_start/recommendations?limit=2")
    assert resp1.status_code == 200
    data1 = resp1.json()
    assert len(data1) == 2
    assert all(it["strategy"] == "popular" for it in data1)
    assert data1[0]["reason"]["strategy"] == "popular"
    assert data1[0]["reason"]["source_movie_id"] is None
    # El más popular debe ser The Dark Knight (rating 9.0, 2.5M votes)
    assert data1[0]["movie"]["id"] == "m3"

    # Caso 2: Usuario que solo votó negativo (u_unhappy)
    resp2 = client.get("/users/u_unhappy/recommendations?limit=2")
    assert resp2.status_code == 200
    data2 = resp2.json()
    assert all(it["strategy"] == "popular" for it in data2)


def test_similar_movies_content_and_cold_start(
    test_setup: tuple[TestClient, RecommenderState],
) -> None:
    """Verifica similares afines con motivo y cold start de película (aislada sin vecinas)."""
    client, _ = test_setup

    # 1. Película con vecinas (Inception -> Christopher Nolan, Sci-Fi)
    resp = client.get("/movies/m1/similar?limit=2")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    first = data[0]
    assert first["strategy"] == "content"
    assert first["reason"]["source_movie_id"] == "m1"
    assert first["reason"]["source_movie_title"] == "Inception"
    assert "Christopher Nolan" in first["reason"]["shared_directors"]

    # 2. Película aislada (sin vecinas afines): devuelve lista vacía sin fallar (200 OK)
    resp_iso = client.get("/movies/m_isolated/similar")
    assert resp_iso.status_code == 200
    assert resp_iso.json() == []


def test_query_routes_never_recompute_or_train(
    test_setup: tuple[TestClient, RecommenderState],
) -> None:
    """Exigencia estricta del plan y de §6.2:

    Las rutas de consulta SOLO leen estructuras precomputadas.
    Cualquier intento de invocar constructores o funciones pesadas en la
    petición HTTP debe fallar inmediatamente.
    """
    client, _ = test_setup

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(
            "Violación de §6.2: Se intentó reentrenar o recomputar similitudes "
            "dentro de una petición HTTP de consulta."
        )

    with patch.object(ContentIndex, "__init__", forbidden), \
         patch.object(NeighborsIndex, "__init__", forbidden), \
         patch.object(PopularityIndex, "__init__", forbidden), \
         patch.object(UserRecommenderIndex, "__init__", forbidden):

        # Estas peticiones deben completarse en memoria sin llamar a ningún constructor
        resp_user = client.get("/users/u1/recommendations?limit=5")
        assert resp_user.status_code == 200

        resp_sim = client.get("/movies/m1/similar?limit=5")
        assert resp_sim.status_code == 200

        resp_cold = client.get("/users/u_cold_start/recommendations?limit=5")
        assert resp_cold.status_code == 200
