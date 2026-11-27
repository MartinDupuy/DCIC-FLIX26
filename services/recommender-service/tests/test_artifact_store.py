"""Pruebas unitarias para ArtifactStore (F2): escritura atómica, huella y corrupción."""

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
from artifact_store import ArtifactStore, build_fingerprint
from content_index import ContentIndex
from domain import Movie, Review
from neighbors import NeighborsIndex
from popularity import PopularityIndex
from state import RecommenderState, RecommenderStatus
from user_recommender import UserRecommenderIndex


def _sample_data() -> tuple[list[Movie], list[Review]]:
    movies = [
        Movie(
            id="m1",
            title="Matrix",
            genres=["Action", "Sci-Fi"],
            directors=["Lana Wachowski"],
            cast=["Keanu Reeves"],
            plot="A hacker discovers simulated reality.",
            imdb_rating=8.7,
            imdb_votes=2000000,
        ),
        Movie(
            id="m2",
            title="Inception",
            genres=["Action", "Sci-Fi"],
            directors=["Christopher Nolan"],
            cast=["Leonardo DiCaprio"],
            plot="A thief enters dreams to plant an idea.",
            imdb_rating=8.8,
            imdb_votes=2400000,
        ),
        Movie(
            id="m3",
            title="Toy Story",
            genres=["Animation", "Comedy"],
            directors=["John Lasseter"],
            cast=["Tom Hanks"],
            plot="Toys come to life when humans leave.",
            imdb_rating=8.3,
            imdb_votes=1000000,
        ),
    ]
    reviews = [
        Review(id="r1", user_id="u1", movie_id="m1", rating=5),
        Review(id="r2", user_id="u1", movie_id="m3", rating=2),
    ]
    return movies, reviews


def test_artifact_store_roundtrip_and_fingerprint_invalidation(tmp_path: Path) -> None:
    movies, reviews = _sample_data()
    ci = ContentIndex(movies)
    ni = NeighborsIndex(ci, top_k=2)
    pi = PopularityIndex(movies)
    uri = UserRecommenderIndex(ci, pi, reviews, top_n=2)

    store = ArtifactStore(tmp_path)
    fp = build_fingerprint(
        data_version="v1",
        movies_count=len(movies),
        reviews_count=len(reviews),
    )
    store.save(fp, ci, ni, pi, uri)

    # Carga exitosa con misma huella
    loaded = store.load(fp, movies, reviews)
    assert loaded is not None
    ci2, ni2, pi2, uri2 = loaded
    assert ci2.matrix is not None and ci.matrix is not None
    assert np.allclose(ci2.matrix.toarray(), ci.matrix.toarray())
    assert np.array_equal(ni2.top_indices, ni.top_indices)
    assert pi2.ranked_movie_ids == pi.ranked_movie_ids
    assert uri2.user_recommendations["u1"] == uri.user_recommendations["u1"]

    # Cambio de data_version invalida el artefacto
    fp_new_ver = build_fingerprint(
        data_version="v2",
        movies_count=len(movies),
        reviews_count=len(reviews),
    )
    assert store.load(fp_new_ver, movies, reviews) is None

    # Cambio en conteo de reseñas invalida el artefacto
    fp_more_reviews = build_fingerprint(
        data_version="v1",
        movies_count=len(movies),
        reviews_count=len(reviews) + 1,
    )
    assert store.load(fp_more_reviews, movies, reviews) is None


def test_artifact_store_detects_corrupted_file(tmp_path: Path) -> None:
    movies, reviews = _sample_data()
    ci = ContentIndex(movies)
    ni = NeighborsIndex(ci, top_k=2)
    pi = PopularityIndex(movies)
    uri = UserRecommenderIndex(ci, pi, reviews, top_n=2)

    store = ArtifactStore(tmp_path)
    fp = build_fingerprint(
        data_version="v1",
        movies_count=len(movies),
        reviews_count=len(reviews),
    )
    active_dir = store.save(fp, ci, ni, pi, uri)

    # Corromper archivo de vecinos
    (active_dir / "neighbors.npz").write_bytes(b"corrupted-bytes")
    assert store.load(fp, movies, reviews) is None


def test_recommender_state_loads_from_artifacts_on_warm_start(tmp_path: Path) -> None:
    movies, reviews = _sample_data()
    loader = MagicMock()
    loader.load_all.return_value = (movies, reviews)
    store = ArtifactStore(tmp_path)

    # Arranque en frío: construye y persiste
    state1 = RecommenderState(loader=loader, artifact_store=store)
    ok1 = asyncio.run(state1.trigger_indexing(trigger_source="cold", data_version="v1"))
    assert ok1 is True
    assert state1.status == RecommenderStatus.READY
    assert state1.loaded_from_artifacts is False

    # Segundo arranque con misma versión: carga artefactos sin reconstruir
    state2 = RecommenderState(loader=loader, artifact_store=store)
    ok2 = asyncio.run(state2.trigger_indexing(trigger_source="warm", data_version="v1"))
    assert ok2 is True
    assert state2.status == RecommenderStatus.READY
    assert state2.loaded_from_artifacts is True

    # Cambio de versión: reconstruye desde cero
    state3 = RecommenderState(loader=loader, artifact_store=store)
    ok3 = asyncio.run(state3.trigger_indexing(trigger_source="new_ver", data_version="v2"))
    assert ok3 is True
    assert state3.loaded_from_artifacts is False
