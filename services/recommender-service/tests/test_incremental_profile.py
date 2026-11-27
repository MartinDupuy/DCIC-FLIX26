"""Pruebas unitarias para actualización incremental de perfil con review.persisted (F4)."""

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

from artifact_store import ArtifactStore
from domain import Movie, Review
from state import RecommenderState, RecommenderStatus


def _build_ready_state(tmp_path: Path) -> RecommenderState:
    movies = [
        Movie(
            id="m1",
            title="Action Hero",
            genres=["Action"],
            directors=["Dir A"],
            cast=["Actor A"],
            plot="Explosive action hero mission.",
            imdb_rating=8.0,
            imdb_votes=50000,
        ),
        Movie(
            id="m2",
            title="Action Sequel",
            genres=["Action"],
            directors=["Dir A"],
            cast=["Actor A"],
            plot="Explosive action hero sequel.",
            imdb_rating=7.8,
            imdb_votes=40000,
        ),
        Movie(
            id="m3",
            title="Space Opera",
            genres=["Sci-Fi"],
            directors=["Dir B"],
            cast=["Actor B"],
            plot="Galactic space battle across stars.",
            imdb_rating=8.5,
            imdb_votes=100000,
        ),
        Movie(
            id="m4",
            title="Space Odyssey",
            genres=["Sci-Fi"],
            directors=["Dir B"],
            cast=["Actor B"],
            plot="Galactic space journey across planets.",
            imdb_rating=8.4,
            imdb_votes=90000,
        ),
    ]
    reviews = [
        Review(id="r1", user_id="u1", movie_id="m1", rating=5),
        Review(id="r2", user_id="u1", movie_id="m3", rating=1),
    ]
    loader = MagicMock()
    loader.load_all.return_value = (movies, reviews)
    state = RecommenderState(loader=loader, artifact_store=ArtifactStore(tmp_path))
    asyncio.run(state.trigger_indexing(trigger_source="test", data_version="v1"))
    assert state.status == RecommenderStatus.READY
    return state


def test_incremental_review_updates_recommendations_and_is_idempotent(tmp_path: Path) -> None:
    state = _build_ready_state(tmp_path)
    assert state.user_recommender_index is not None

    before_ids = [
        item.movie_id for item in state.user_recommender_index.get_recommendations("u1", limit=10)
    ]
    # Inicialmente m2 (Action) está recomendada porque u1 puntuó m1 con 5
    assert "m2" in before_ids

    # Usuario califica m2 con 5 -> m2 sale de no vistas y se recalcula el perfil
    applied = asyncio.run(
        state.apply_review_persisted(
            event_id="evt-1",
            user_id="u1",
            movie_id="m2",
            rating=5,
            review_id="r_new",
        )
    )
    assert applied is True
    after_ids = [
        item.movie_id for item in state.user_recommender_index.get_recommendations("u1", limit=10)
    ]
    assert "m2" not in after_ids
    assert state.reviews_count == 3

    # Mismo event_id por segunda vez -> idempotente (no se aplica de nuevo)
    dup = asyncio.run(
        state.apply_review_persisted(
            event_id="evt-1",
            user_id="u1",
            movie_id="m4",
            rating=5,
            review_id="r_dup",
        )
    )
    assert dup is False
    assert state.reviews_count == 3
