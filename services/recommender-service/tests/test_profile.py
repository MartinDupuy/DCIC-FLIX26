from profile import (
    IMPUTED_REVIEW_CONFIDENCE,
    build_user_profile_from_reviews,
    compute_weighted_history,
)

import numpy as np
import pytest
from content_index import ContentIndex
from domain import Movie, Review


def test_compute_weighted_history_attenuates_imputed_reviews() -> None:
    reviews = [
        Review(id="r1", user_id="u1", movie_id="m1", rating=2.0, is_imputed=False),
        Review(id="r2", user_id="u1", movie_id="m2", rating=5.0, is_imputed=False),
        Review(id="r3", user_id="u1", movie_id="m3", rating=5.0, is_imputed=True),
    ]
    weighted = dict(compute_weighted_history(reviews))
    assert "m1" not in weighted
    assert weighted["m2"] == pytest.approx(1.0)
    assert weighted["m3"] == pytest.approx(IMPUTED_REVIEW_CONFIDENCE)
    assert weighted["m3"] == pytest.approx(weighted["m2"] * 0.5)


def test_compute_weighted_history_fallback_uniform_ratings() -> None:
    reviews = [
        Review(id="r1", user_id="u1", movie_id="m1", rating=4.0, is_imputed=False),
        Review(id="r2", user_id="u1", movie_id="m2", rating=4.0, is_imputed=True),
    ]
    weighted = dict(compute_weighted_history(reviews))
    assert weighted["m1"] == pytest.approx(1.0)
    assert weighted["m2"] == pytest.approx(0.5)


def test_build_user_profile_from_reviews_l2_normalized() -> None:
    movies = [
        Movie(id="m1", title="Space One", genres=["Sci-Fi"], plot="space galaxy star"),
        Movie(id="m2", title="Space Two", genres=["Sci-Fi"], plot="planet orbit cosmos"),
    ]
    idx = ContentIndex(movies)
    assert idx.matrix is not None
    reviews = [
        Review(id="r1", user_id="u1", movie_id="m1", rating=5.0),
        Review(id="r2", user_id="u1", movie_id="m2", rating=2.0),
    ]
    weighted, vec = build_user_profile_from_reviews(reviews, idx.matrix, idx.movie_id_to_idx)
    assert len(weighted) == 1
    assert vec is not None
    norm = float(np.linalg.norm(vec.toarray()))
    assert norm == pytest.approx(1.0, abs=1e-5)
