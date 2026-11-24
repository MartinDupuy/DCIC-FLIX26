import numpy as np
import pytest
from domain import Movie, Review
from svd_model import SVDCollaborativeModel


def test_svds_vs_dense_svd_projector_equality() -> None:
    """Verifica que el proyector V_k @ V_k^T de svds coincida con SVD densa (N7)."""
    # Matriz 4 usuarios x 5 películas
    movies = [Movie(id=f"m{i}") for i in range(5)]
    reviews = [
        Review(id="r1", user_id="u0", movie_id="m0", rating=5.0),
        Review(id="r2", user_id="u0", movie_id="m1", rating=3.0),
        Review(id="r3", user_id="u1", movie_id="m1", rating=4.0),
        Review(id="r4", user_id="u1", movie_id="m2", rating=2.0),
        Review(id="r5", user_id="u2", movie_id="m2", rating=5.0),
        Review(id="r6", user_id="u2", movie_id="m3", rating=1.0),
        Review(id="r7", user_id="u3", movie_id="m3", rating=4.0),
        Review(id="r8", user_id="u3", movie_id="m4", rating=2.0),
    ]

    k = 2
    model = SVDCollaborativeModel(variant="centered", n_factors=k, random_state=42)
    model.fit(movies, reviews)
    assert model.is_fitted and model.V_k is not None

    # Reconstruir matriz densa R centrada exactamente igual
    R_dense = np.zeros((4, 5), dtype=np.float64)
    # u0: mean = 4.0 -> m0: +1.0, m1: -1.0
    R_dense[0, 0] = 1.0
    R_dense[0, 1] = -1.0
    # u1: mean = 3.0 -> m1: +1.0, m2: -1.0
    R_dense[1, 1] = 1.0
    R_dense[1, 2] = -1.0
    # u2: mean = 3.0 -> m2: +2.0, m3: -2.0
    R_dense[2, 2] = 2.0
    R_dense[2, 3] = -2.0
    # u3: mean = 3.0 -> m3: +1.0, m4: -1.0
    R_dense[3, 3] = 1.0
    R_dense[3, 4] = -1.0

    _, _, vt_dense = np.linalg.svd(R_dense, full_matrices=False)
    # Tomar los 2 factores dominantes de SVD densa
    p_dense = vt_dense[:k].T @ vt_dense[:k]
    p_svds = model.V_k @ model.V_k.T

    # Comparamos proyectores, no vectores sueltos (invariante ante signos)
    diff = np.max(np.abs(p_dense - p_svds))
    assert diff < 1e-4, f"Diferencia de proyectores demasiado grande: {diff}"


def test_fold_in_matches_ru_v_vt() -> None:
    """Verifica que el fold-in de un usuario coincida exactamente con r_u @ V_k @ V_k^T."""
    movies = [Movie(id=f"m{i}") for i in range(4)]
    reviews = [
        Review(id="r1", user_id="u0", movie_id="m0", rating=5.0),
        Review(id="r2", user_id="u0", movie_id="m1", rating=1.0),
        Review(id="r3", user_id="u1", movie_id="m1", rating=5.0),
        Review(id="r4", user_id="u1", movie_id="m2", rating=2.0),
        Review(id="r5", user_id="u2", movie_id="m2", rating=4.0),
        Review(id="r6", user_id="u2", movie_id="m3", rating=1.0),
    ]

    model = SVDCollaborativeModel(variant="centered", n_factors=2, random_state=42)
    model.fit(movies, reviews)
    assert model.V_k is not None

    # Usuario u_test con notas en m0 (5.0) y m1 (1.0), media = 3.0 -> r_u = [+2, -2, 0, 0]
    u_test_reviews = [
        Review(id="rt1", user_id="u_test", movie_id="m0", rating=5.0),
        Review(id="rt2", user_id="u_test", movie_id="m1", rating=1.0),
    ]
    unseen = ["m2", "m3"]
    scores = model.score_single_user(u_test_reviews, unseen)

    r_u = np.array([2.0, -2.0, 0.0, 0.0], dtype=np.float32)
    expected_full = r_u @ model.V_k @ model.V_k.T
    expected_unseen = np.array([expected_full[2], expected_full[3]], dtype=np.float32)

    assert scores[0] == pytest.approx(expected_unseen[0], abs=1e-5)
    assert scores[1] == pytest.approx(expected_unseen[1], abs=1e-5)


def test_zero_variance_user_and_unreviewed_movie_nan() -> None:
    """Verifica que usuarios con fila centrada nula y películas sin reseñas den NaN (N7)."""
    movies = [
        Movie(id="m_active1"),
        Movie(id="m_active2"),
        Movie(id="m_unreviewed"),  # Sin reseñas en entrenamiento
    ]
    train_reviews = [
        Review(id="r1", user_id="u_normal", movie_id="m_active1", rating=5.0),
        Review(id="r2", user_id="u_normal", movie_id="m_active2", rating=1.0),
        Review(id="r3", user_id="u2", movie_id="m_active1", rating=4.0),
        Review(id="r4", user_id="u2", movie_id="m_active2", rating=2.0),
    ]

    model = SVDCollaborativeModel(variant="centered", n_factors=1, random_state=42)
    model.fit(movies, train_reviews)

    # 1. Película sin reseñas debe dar NaN incluso con usuario normal
    u_normal_revs = [
        Review(id="rn1", user_id="u_normal", movie_id="m_active1", rating=5.0),
        Review(id="rn2", user_id="u_normal", movie_id="m_active2", rating=1.0),
    ]
    scores = model.score_single_user(u_normal_revs, ["m_active2", "m_unreviewed"])
    assert not np.isnan(scores[0])  # m_active2 es activa y tiene score
    assert np.isnan(scores[1])  # m_unreviewed no tiene reseñas de entrenamiento -> NaN

    # 2. Usuario con todas las calificaciones iguales (varianza 0 centrado -> fila nula)
    u_flat_revs = [
        Review(id="rf1", user_id="u_flat", movie_id="m_active1", rating=3.0),
        Review(id="rf2", user_id="u_flat", movie_id="m_active2", rating=3.0),
    ]
    scores_flat = model.score_single_user(u_flat_revs, ["m_active2", "m_unreviewed"])
    assert np.all(np.isnan(scores_flat))


def test_imputed_reviews_excluded_from_matrix() -> None:
    """Verifica que las reseñas imputadas NO entren a la matriz de SVD ni a la media (N2/N7)."""
    movies = [Movie(id="m1"), Movie(id="m2")]
    reviews = [
        Review(id="r1", user_id="u1", movie_id="m1", rating=5.0, is_imputed=False),
        Review(id="r2", user_id="u1", movie_id="m2", rating=1.0, is_imputed=False),
        # Reseña imputada de u1: no debe alterar la media de u1 ni formar parte de SVD
        Review(id="r3_imp", user_id="u1", movie_id="m2", rating=10.0, is_imputed=True),
    ]

    model = SVDCollaborativeModel(variant="centered", n_factors=1, random_state=42)
    model.fit(movies, reviews)

    # Media de u1 debe ser (5.0 + 1.0) / 2 = 3.0, ignorando la imputada de 10.0
    assert model.user_means["u1"] == pytest.approx(3.0)


def test_svd_determinism() -> None:
    """Verifica que dos ajustes de SVD con la misma semilla produzcan resultados idénticos."""
    movies = [Movie(id=f"m{i}") for i in range(5)]
    reviews = [
        Review(id=f"r{i}", user_id=f"u{i%3}", movie_id=f"m{i}", rating=float((i%5)+1))
        for i in range(15)
    ]

    m1 = SVDCollaborativeModel(n_factors=2, random_state=42).fit(movies, reviews)
    m2 = SVDCollaborativeModel(n_factors=2, random_state=42).fit(movies, reviews)

    assert m1.V_k is not None and m2.V_k is not None
    assert np.allclose(m1.V_k, m2.V_k, atol=1e-6)
