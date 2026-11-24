from diagnostics import _calculate_quantiles, compute_dataset_diagnostics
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
