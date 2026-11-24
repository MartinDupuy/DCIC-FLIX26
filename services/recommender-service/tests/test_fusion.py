import numpy as np
import pytest
from fusion import compute_rrf_single_user


def test_rrf_known_ranks_manual_calculation() -> None:
    """Verifica el cálculo manual exacto de RRF con constante k=60."""
    movies = ["m_alpha", "m_beta", "m_gamma"]
    # Fuente 1 (Contenido): alpha (1.0), beta (0.5), gamma (0.1) -> ranks: 1, 2, 3
    # Fuente 2 (Popularidad): beta (10.0), alpha (8.0), gamma (5.0) -> ranks: 1, 2, 3
    scores = {
        "content": np.array([1.0, 0.5, 0.1], dtype=np.float32),
        "popularity": np.array([8.0, 10.0, 5.0], dtype=np.float32),
    }
    weights = {"content": 1.0, "popularity": 0.5}
    k = 60

    # Cálculos esperados:
    # m_alpha: content rank 1, pop rank 2 -> 1.0 / (60 + 1) + 0.5 / (60 + 2) = 1/61 + 0.5/62
    # m_beta:  content rank 2, pop rank 1 -> 1.0 / (60 + 2) + 0.5 / (60 + 1) = 1/62 + 0.5/61
    # m_gamma: content rank 3, pop rank 3 -> 1.0 / (60 + 3) + 0.5 / (60 + 3) = 1.5 / 63
    exp_alpha = (1.0 / 61.0) + (0.5 / 62.0)
    exp_beta = (1.0 / 62.0) + (0.5 / 61.0)
    exp_gamma = (1.0 / 63.0) + (0.5 / 63.0)

    fused = compute_rrf_single_user(movies, scores, weights, k=k)
    fused_dict = dict(fused)

    assert fused_dict["m_alpha"] == pytest.approx(exp_alpha, abs=1e-6)
    assert fused_dict["m_beta"] == pytest.approx(exp_beta, abs=1e-6)
    assert fused_dict["m_gamma"] == pytest.approx(exp_gamma, abs=1e-6)
    assert exp_alpha > exp_beta > exp_gamma
    assert [mid for mid, _ in fused] == ["m_alpha", "m_beta", "m_gamma"]


def test_rrf_deterministic_tie_breaking() -> None:
    """Verifica que empates en scores se resuelvan de forma determinística por movie_id."""
    movies = ["m_zebra", "m_apple", "m_mango"]
    # Todas las películas tienen exactamente el mismo score en ambas fuentes
    scores = {
        "content": np.array([0.0, 0.0, 0.0], dtype=np.float32),
        "popularity": np.array([5.0, 5.0, 5.0], dtype=np.float32),
    }
    weights = {"content": 1.0, "popularity": 1.0}

    fused = compute_rrf_single_user(movies, scores, weights, k=60)
    # Por desempate alfabético de ID, m_apple debe ir primero, luego m_mango, luego m_zebra
    assert [mid for mid, _ in fused] == ["m_apple", "m_mango", "m_zebra"]


def test_rrf_unranked_items_nan_support() -> None:
    """Verifica que ítems con NaN en una fuente (ej. películas sin reseñas en SVD)

    no reciban rango en esa fuente y aporten 0 al RRF (Decisión N7).
    """
    movies = ["m_active1", "m_active2", "m_unreviewed"]
    # Contenido rankea las 3
    # SVD solo tiene score para m_active1 y m_active2; m_unreviewed es NaN
    scores = {
        "content": np.array([1.0, 0.5, 0.8], dtype=np.float32),
        "svd": np.array([2.0, 5.0, np.nan], dtype=np.float32),
    }
    weights = {"content": 1.0, "svd": 1.0}

    fused = compute_rrf_single_user(movies, scores, weights, k=60)
    fused_dict = dict(fused)

    # m_unreviewed solo recibe aporte de contenido (puesto 2 en contenido: 1.0 / (60 + 2))
    assert fused_dict["m_unreviewed"] == pytest.approx(1.0 / 62.0)
    # m_active2 recibe aporte de contenido (puesto 3) + SVD (puesto 1: 1.0 / (60 + 1))
    assert fused_dict["m_active2"] == pytest.approx(1.0 / 63.0 + 1.0 / 61.0)
    # m_active1 recibe aporte de contenido (puesto 1) + SVD (puesto 2: 1.0 / (60 + 2))
    assert fused_dict["m_active1"] == pytest.approx(1.0 / 61.0 + 1.0 / 62.0)



def test_rrf_source_absent_fallback() -> None:
    """Verifica degradación elegante cuando falta una fuente o tiene peso 0."""
    movies = ["m1", "m2"]
    scores = {"popularity": np.array([3.0, 8.0], dtype=np.float32)}
    # w_content configurado pero no presente en scores
    weights = {"content": 1.0, "popularity": 1.0}

    fused = compute_rrf_single_user(movies, scores, weights, k=60)
    assert len(fused) == 2
    # m2 tiene mayor score de popularidad (8.0 vs 3.0), debe salir primero
    assert fused[0][0] == "m2"
    assert fused[1][0] == "m1"


def test_rrf_regression_single_source_identity() -> None:
    """Propiedad matemática exigida por N6:

    1. Con w_pop = 0, RRF reproduce EXACTAMENTE el orden del modelo de contenido (A+).
    2. Con w_content = 0, RRF reproduce EXACTAMENTE el orden del modelo de popularidad.
    """
    n = 200
    movies = [f"m_{i:04d}" for i in range(n)]
    rng = np.random.default_rng(12345)
    c_scores = rng.random(n).astype(np.float32)
    p_scores = rng.random(n).astype(np.float32)

    scores = {"content": c_scores, "popularity": p_scores}

    # 1. Regresión A+ con w_pop = 0
    fused_content_only = compute_rrf_single_user(
        movies, scores, {"content": 1.0, "popularity": 0.0}, k=60
    )
    direct_content_order = np.lexsort((movies, -c_scores))
    expected_content_ids = [movies[i] for i in direct_content_order]
    actual_content_ids = [mid for mid, _ in fused_content_only]
    assert actual_content_ids == expected_content_ids, "Fallo de regresión A+ (w_pop=0)"

    # 2. Regresión Popularidad con w_content = 0
    fused_pop_only = compute_rrf_single_user(
        movies, scores, {"content": 0.0, "popularity": 1.0}, k=60
    )
    direct_pop_order = np.lexsort((movies, -p_scores))
    expected_pop_ids = [movies[i] for i in direct_pop_order]
    actual_pop_ids = [mid for mid, _ in fused_pop_only]
    assert actual_pop_ids == expected_pop_ids, "Fallo de regresión Popularidad (w_content=0)"


def test_rrf_dominant_source_tracking() -> None:
    """Verifica que return_dominant_source identifique la fuente de mayor aporte por ítem."""
    movies = ["m_cont", "m_pop"]
    # m_cont gana en contenido (1.0 vs 0.1), m_pop gana en popularidad (100.0 vs 1.0)
    scores = {
        "content": np.array([1.0, 0.1], dtype=np.float32),
        "popularity": np.array([1.0, 100.0], dtype=np.float32),
    }
    weights = {"content": 1.0, "popularity": 1.0}

    fused = compute_rrf_single_user(movies, scores, weights, k=60, return_dominant_source=True)
    assert len(fused) == 2

    by_id = {mid: (score, src) for mid, score, src in fused}
    assert by_id["m_cont"][1] == "content"
    assert by_id["m_pop"][1] == "popularity"
