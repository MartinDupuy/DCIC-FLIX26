from diagnostics import (
    _calculate_quantiles,
    compute_dataset_diagnostics,
    preference_signal_report,
)
from domain import Movie, Review


def test_calculate_quantiles() -> None:
    # Caso serie vacía
    q_empty = _calculate_quantiles([])
    assert q_empty["mean"] == 0.0
    assert q_empty["median"] == 0.0

    # Caso único valor
    q_single = _calculate_quantiles([10])
    assert q_single["min"] == 10.0
    assert q_single["median"] == 10.0
    assert q_single["max"] == 10.0
    assert q_single["mean"] == 10.0

    # Caso serie conocida [1, 2, 3, 4, 5]
    q_odd = _calculate_quantiles([1, 2, 3, 4, 5])
    assert q_odd["min"] == 1.0
    assert q_odd["median"] == 3.0
    assert q_odd["max"] == 5.0
    assert q_odd["mean"] == 3.0
    assert q_odd["p25"] == 2.0
    assert q_odd["p75"] == 4.0


def test_compute_dataset_diagnostics_synthetic() -> None:
    movies = [
        Movie(id="m1", title="Movie 1"),
        Movie(id="m2", title="Movie 2"),
        Movie(id="m3", title="Movie 3"),
        Movie(id="m4_cold", title="Movie 4 (Cold)"),
    ]

    reviews = [
        # u1 califica m1 (orig) y m2 (orig)
        Review(id="r1", movie_id="m1", user_id="u1", rating=5.0, is_imputed=False),
        Review(id="r2", movie_id="m2", user_id="u1", rating=3.0, is_imputed=False),
        # u2 califica m1 (imputed)
        Review(id="r3", movie_id="m1", user_id="u2", rating=4.0, is_imputed=True),
    ]

    diag = compute_dataset_diagnostics(movies, reviews)

    # 1. Dimensiones básicas
    assert diag["total_movies"] == 4
    assert diag["total_reviews"] == 3
    assert diag["total_users"] == 2
    assert diag["movies_with_reviews"] == 2  # m1, m2
    assert diag["movies_in_catalog_with_reviews"] == 2
    assert diag["movies_without_reviews"] == 2  # m3, m4_cold
    assert diag["pct_movies_without_reviews"] == 50.0

    # 2. Densidad de matriz: 3 interacciones / (2 usuarios * 4 películas) = 3 / 8 = 0.375 (37.5%)
    assert diag["matrix_density"] == 0.375
    assert diag["matrix_density_pct"] == 37.5

    # 3. Procedencia: 2 originales, 1 imputada
    assert diag["original_reviews_count"] == 2
    assert diag["imputed_reviews_count"] == 1
    assert round(diag["pct_imputed_reviews"], 2) == 33.33
    assert diag["mean_original_rating"] == 4.0  # (5 + 3) / 2
    assert diag["mean_imputed_rating"] == 4.0  # 4.0
    assert diag["mean_global_rating"] == 4.0  # (5 + 3 + 4) / 3

    # 4. Cuantiles
    u_q = diag["reviews_per_user_quantiles"]
    assert u_q["min"] == 1.0  # u2 tiene 1 reseña
    assert u_q["max"] == 2.0  # u1 tiene 2 reseñas
    assert u_q["median"] == 1.5


def test_preference_signal_report_no_signal() -> None:
    movies = [
        Movie(id=f"m_a{i}", title=f"Action {i}", genres=["Action"], imdb_rating=5.0)
        for i in range(6)
    ] + [
        Movie(id=f"m_c{i}", title=f"Comedy {i}", genres=["Comedy"], imdb_rating=5.0)
        for i in range(6)
    ]
    reviews = []
    for u in range(6):
        reviews.append(
            Review(id=f"ra_{u}", user_id=f"u{u}", movie_id=f"m_a{u}", rating=4.0)
        )
        reviews.append(
            Review(id=f"rc_{u}", user_id=f"u{u}", movie_id=f"m_c{u}", rating=4.0)
        )

    rep = preference_signal_report(movies, reviews, permutations=100, seed=42)
    assert rep["users_evaluated"] == 6
    assert rep["real_concentration"] == 0.5
    assert rep["p_value"] > 0.2


def test_preference_signal_report_strong_signal() -> None:
    movies = [
        Movie(id=f"m_a{i}", title=f"Action {i}", genres=["Action"], imdb_rating=9.0)
        for i in range(6)
    ] + [
        Movie(id=f"m_c{i}", title=f"Comedy {i}", genres=["Comedy"], imdb_rating=3.0)
        for i in range(6)
    ]
    reviews = []
    # u0..u2 solo ven Action con rating 5; u3..u5 solo ven Comedy con rating 1
    for u in range(3):
        for i in range(2):
            reviews.append(
                Review(
                    id=f"ra_{u}_{i}",
                    user_id=f"u{u}",
                    movie_id=f"m_a{u * 2 + i}",
                    rating=5.0,
                )
            )
    for u in range(3, 6):
        for i in range(2):
            reviews.append(
                Review(
                    id=f"rc_{u}_{i}",
                    user_id=f"u{u}",
                    movie_id=f"m_c{(u - 3) * 2 + i}",
                    rating=1.0,
                )
            )

    rep = preference_signal_report(movies, reviews, permutations=100, seed=42)
    assert rep["users_evaluated"] == 6
    assert rep["real_concentration"] == 1.0
    assert rep["permuted_concentration_mean"] < 0.85
    assert rep["p_value"] <= 0.05
    assert rep["rating_imdb_correlation"] > 0.9

