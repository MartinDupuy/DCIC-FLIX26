import numpy as np
import pytest
from domain import Movie, Review
from evaluate import compute_hit_rate, compute_ndcg, evaluate_offline, format_markdown_table


def test_metric_calculations_manual_cases() -> None:
    # 1. HitRate@10
    assert compute_hit_rate(1, k=10) == 1.0
    assert compute_hit_rate(5, k=10) == 1.0
    assert compute_hit_rate(10, k=10) == 1.0
    assert compute_hit_rate(11, k=10) == 0.0
    assert compute_hit_rate(None, k=10) == 0.0

    # 2. NDCG@10
    # rank 1: 1 / log2(2) = 1.0
    assert compute_ndcg(1, k=10) == pytest.approx(1.0, abs=1e-5)
    # rank 2: 1 / log2(3) = 0.63092975
    assert compute_ndcg(2, k=10) == pytest.approx(1.0 / np.log2(3), abs=1e-5)
    # rank 3: 1 / log2(4) = 0.5
    assert compute_ndcg(3, k=10) == pytest.approx(0.5, abs=1e-5)
    # rank 10: 1 / log2(11) = 0.2890648
    assert compute_ndcg(10, k=10) == pytest.approx(1.0 / np.log2(11), abs=1e-5)
    # rank 11 (fuera de top 10) -> 0.0
    assert compute_ndcg(11, k=10) == 0.0
    assert compute_ndcg(None, k=10) == 0.0


def test_offline_evaluation_synthetic_and_reproducibility() -> None:
    movies = [
        Movie(id="m_sci_1", title="SciFi 1", genres=["Sci-Fi", "Action"]),
        Movie(id="m_sci_2", title="SciFi 2", genres=["Sci-Fi", "Action"]),
        Movie(id="m_sci_3", title="SciFi 3", genres=["Sci-Fi", "Adventure"]),
        Movie(id="m_rom_1", title="Romance 1", genres=["Romance", "Drama"]),
        Movie(id="m_rom_2", title="Romance 2", genres=["Romance", "Drama"]),
        Movie(id="m_rom_3", title="Romance 3", genres=["Romance", "Comedy"]),
    ]

    reviews = [
        # u_sci le encantan las de SciFi (3 positivas >= 4.0)
        Review(id="r1", movie_id="m_sci_1", user_id="u_sci", rating=5.0),
        Review(id="r2", movie_id="m_sci_2", user_id="u_sci", rating=5.0),
        Review(id="r3", movie_id="m_sci_3", user_id="u_sci", rating=4.5),
        # u_rom le encantan las de Romance (3 positivas >= 4.0)
        Review(id="r4", movie_id="m_rom_1", user_id="u_rom", rating=5.0),
        Review(id="r5", movie_id="m_rom_2", user_id="u_rom", rating=4.5),
        Review(id="r6", movie_id="m_rom_3", user_id="u_rom", rating=5.0),
    ]

    res1, n1 = evaluate_offline(movies, reviews, k=3, seed=42)
    res2, n2 = evaluate_offline(movies, reviews, k=3, seed=42)

    # 1. Reproducibilidad exacta con misma semilla
    assert n1 == n2 == 2
    assert res1["content"]["hit_rate"] == res2["content"]["hit_rate"]
    assert res1["content"]["ndcg"] == res2["content"]["ndcg"]
    assert res1["popularity"]["hit_rate"] == res2["popularity"]["hit_rate"]
    assert res1["random"]["hit_rate"] == res2["random"]["hit_rate"]

    # 2. El modelo de contenido debe capturar la afinidad temática
    assert res1["content"]["hit_rate"] >= res1["random"]["hit_rate"]
    assert res1["content"]["ndcg"] >= res1["random"]["ndcg"]

    # 3. Formato de la tabla Markdown
    table = format_markdown_table(res1, n1, k=3)
    assert "Resultados de Evaluación Offline" in table
    assert "| **Filtrado por Contenido (A+)** |" in table
    assert "| Popularidad Bayesiana (Baseline) |" in table
    assert "| Selección Aleatoria (Baseline) |" in table


def test_offline_evaluation_empty_data() -> None:
    res, n = evaluate_offline([], [], k=10)
    assert n == 0
    assert res["content"]["hit_rate"] == 0.0
    assert res["content"]["ndcg"] == 0.0
