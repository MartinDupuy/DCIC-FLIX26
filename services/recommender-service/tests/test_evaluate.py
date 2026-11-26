import numpy as np
import pytest
from domain import Movie, Review
from evaluate import (
    compute_bootstrap_ci,
    compute_hit_rate,
    compute_ndcg,
    compute_paired_comparison,
    compute_percentile_rank,
    evaluate_random_model,
    get_user_numeric_id,
    get_user_split,
    partition_dataset,
)


def test_metric_calculations_manual_cases() -> None:
    # 1. HitRate@10
    assert compute_hit_rate(1, k=10) == 1.0
    assert compute_hit_rate(5, k=10) == 1.0
    assert compute_hit_rate(10, k=10) == 1.0
    assert compute_hit_rate(11, k=10) == 0.0
    assert compute_hit_rate(None, k=10) == 0.0

    # 2. NDCG@10
    assert compute_ndcg(1, k=10) == pytest.approx(1.0, abs=1e-5)
    assert compute_ndcg(2, k=10) == pytest.approx(1.0 / np.log2(3), abs=1e-5)
    assert compute_ndcg(3, k=10) == pytest.approx(0.5, abs=1e-5)
    assert compute_ndcg(10, k=10) == pytest.approx(1.0 / np.log2(11), abs=1e-5)
    assert compute_ndcg(11, k=10) == 0.0
    assert compute_ndcg(None, k=10) == 0.0


def test_user_parity_deterministic() -> None:
    """Verifica que la asignación par/impar sea determinística y no use hash()."""
    assert get_user_numeric_id("usr_0001") == 1
    assert get_user_split("usr_0001") == "report"

    assert get_user_numeric_id("usr_0002") == 2
    assert get_user_split("usr_0002") == "tune"

    assert get_user_numeric_id("u42") == 42
    assert get_user_split("u42") == "tune"


def test_partition_no_data_leakage_and_original_only() -> None:
    """Exigencia estricta de N3:

    1. Ninguna reseña retenida debe aparecer en el conjunto de entrenamiento global.
    2. Las reseñas imputadas NUNCA deben seleccionarse como ground truth retenido.
    3. Se selecciona la reseña más reciente según fecha.
    4. Usuarios con menos de 5 reseñas de entrenamiento no son elegibles para test.
    """
    movies = [Movie(id=f"m{i}", title=f"Film {i}") for i in range(1, 15)]

    reviews = [
        # u_valid: 6 reseñas originales positivas con distintas fechas
        Review(
            id="r_old",
            movie_id="m1",
            user_id="u_valid_02",
            rating=5.0,
            date="2020-01-01",
            is_imputed=False,
        ),
        Review(
            id="r_mid1",
            movie_id="m2",
            user_id="u_valid_02",
            rating=4.0,
            date="2021-01-01",
            is_imputed=False,
        ),
        Review(
            id="r_mid2",
            movie_id="m3",
            user_id="u_valid_02",
            rating=4.5,
            date="2022-01-01",
            is_imputed=False,
        ),
        Review(
            id="r_mid3",
            movie_id="m4",
            user_id="u_valid_02",
            rating=5.0,
            date="2023-01-01",
            is_imputed=False,
        ),
        Review(
            id="r_mid4",
            movie_id="m5",
            user_id="u_valid_02",
            rating=4.0,
            date="2024-01-01",
            is_imputed=False,
        ),
        # Más reciente pero es IMPUTADA -> NO debe ser retenida ni entrar al train (fuga temporal)
        Review(
            id="r_imputed_recent",
            movie_id="m6",
            user_id="u_valid_02",
            rating=5.0,
            date="2026-05-01",
            is_imputed=True,
        ),
        # Imputada ANTERIOR -> debe permanecer en el entrenamiento
        Review(
            id="r_imputed_prior",
            movie_id="m5",
            user_id="u_valid_02",
            rating=4.5,
            date="2024-06-01",
            is_imputed=True,
        ),
        # Más reciente ORIGINAL -> ESTA debe ser la retenida
        Review(
            id="r_target_orig",
            movie_id="m7",
            user_id="u_valid_02",
            rating=4.5,
            date="2025-12-01",
            is_imputed=False,
        ),
        # u_short: solo 3 reseñas -> len(train) < 5 -> NO elegible
        Review(id="s1", movie_id="m1", user_id="u_short_01", rating=5.0, is_imputed=False),
        Review(id="s2", movie_id="m2", user_id="u_short_01", rating=4.0, is_imputed=False),
        Review(id="s3", movie_id="m3", user_id="u_short_01", rating=5.0, is_imputed=False),
    ]

    train_reviews, eval_records, stats = partition_dataset(movies, reviews, min_train_reviews=5)

    # 1. Comprobación de elegibilidad
    assert stats["eligible_users"] == 1
    assert stats["total_users"] == 2
    assert stats["excluded_future_reviews_count"] == 1
    assert stats["undated_reviews_count"] == 3
    rec = eval_records[0]
    assert rec.user_id == "u_valid_02"
    assert rec.target_movie_id == "m7"
    assert rec.test_review.id == "r_target_orig"
    assert rec.split == "tune"  # 02 es par

    # 2. Comprobación estricta de CERO FUGA DE INFORMACIÓN (N3 + EV-2)
    train_ids = {r.id for r in train_reviews}
    user_train_ids = {r.id for r in rec.train_reviews}
    assert "r_target_orig" not in train_ids, "Fuga de datos: la reseña retenida está en el train"
    assert "r_imputed_recent" not in train_ids, "Fuga temporal: reseña posterior en train global"
    assert "r_imputed_recent" not in user_train_ids, "Fuga temporal: reseña posterior en perfil"
    assert "r_imputed_prior" in train_ids and "r_imputed_prior" in user_train_ids
    assert "s1" in train_ids
    assert len(train_reviews) == len(reviews) - 2


def test_partition_dataset_mixed_datetime_and_iso_strings() -> None:
    from datetime import datetime, timezone

    movies = [Movie(id=f"m{i}", title=f"M{i}") for i in range(1, 8)]
    reviews = [
        Review(id="r1", movie_id="m1", user_id="u_02", rating=4.0, date=datetime(2020, 1, 1)),
        Review(id="r2", movie_id="m2", user_id="u_02", rating=4.0, date="2021-01-01T10:00:00Z"),
        Review(
            id="r3",
            movie_id="m3",
            user_id="u_02",
            rating=4.0,
            date=datetime(2022, 1, 1, tzinfo=timezone.utc),
        ),
        Review(id="r4", movie_id="m4", user_id="u_02", rating=4.0, date="2023-01-01 12:00:00"),
        Review(id="r5", movie_id="m5", user_id="u_02", rating=4.0, date="2024-01-01"),
        Review(id="r6", movie_id="m6", user_id="u_02", rating=5.0, date="2025-01-01T00:00:00Z"),
        Review(
            id="r7_future_neg",
            movie_id="m7",
            user_id="u_02",
            rating=1.0,
            date=datetime(2025, 6, 1, tzinfo=timezone.utc),
        ),
    ]
    train_reviews, eval_records, stats = partition_dataset(movies, reviews, min_train_reviews=5)
    assert len(eval_records) == 1
    assert eval_records[0].test_review.id == "r6"
    assert {r.id for r in train_reviews}.isdisjoint({"r6", "r7_future_neg"})
    assert stats["excluded_future_reviews_count"] == 1


def test_paired_comparison_and_adoption_verdict() -> None:
    """Verifica el cálculo de diferencia pareada de NDCG@10, SE y dictamen N5."""
    # Caso 1: Candidato supera al baseline por más de 2 SE sin caída de cobertura -> ADOPTABLE
    cand = evaluate_random_model([], [])
    base = evaluate_random_model([], [])

    cand.ndcg_per_user = [1.0, 0.8, 0.5, 1.0, 0.9, 0.7, 0.8, 0.9, 1.0, 0.8]
    base.ndcg_per_user = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    cand.coverage = 0.50
    base.coverage = 0.50

    comp = compute_paired_comparison(cand, base)
    assert comp["delta_mean"] > 0.0
    assert comp["t_stat"] >= 2.0
    assert "ADOPTABLE" in comp["verdict"]

    # Caso 2: Caída de cobertura mayor al 20% relativo -> NO ADOPTABLE
    cand.coverage = 0.35  # (0.35 - 0.50) / 0.50 = -30%
    comp_cov = compute_paired_comparison(cand, base)
    assert "NO ADOPTABLE (Degradación de cobertura" in comp_cov["verdict"]


def test_percentile_rank_and_bootstrap_ci() -> None:
    """Verifica el cálculo del percentil del positivo retenido y su IC bootstrap."""
    assert compute_percentile_rank(1, 100) == pytest.approx(1.0)
    assert compute_percentile_rank(100, 100) == pytest.approx(0.0)
    assert compute_percentile_rank(None, 100) == pytest.approx(0.0)
    assert compute_percentile_rank(1, 1) == pytest.approx(0.0)

    values = [0.2, 0.4, 0.6, 0.8, 1.0]
    lo1, hi1 = compute_bootstrap_ci(values, n_boot=200, seed=42)
    lo2, hi2 = compute_bootstrap_ci(values, n_boot=200, seed=42)
    assert (lo1, hi1) == (lo2, hi2)
    assert 0.2 <= lo1 <= float(np.mean(values)) <= hi1 <= 1.0
    assert compute_bootstrap_ci([], n_boot=200, seed=42) == (0.0, 0.0)


def test_evaluate_content_matches_production_ranking_and_pop_fill() -> None:
    from content_index import ContentIndex
    from evaluate import EvalUserRecord, evaluate_content_model
    from popularity import PopularityIndex
    from user_recommender import UserRecommenderIndex

    movies = [
        Movie(
            id="m_seen",
            title="Space Alpha",
            genres=["Sci-Fi"],
            plot="space rocket orbit",
            imdb_rating=7.0,
            imdb_votes=100,
        ),
        Movie(
            id="m_sim",
            title="Space Beta",
            genres=["Sci-Fi"],
            plot="space rocket galaxy",
            imdb_rating=7.0,
            imdb_votes=100,
        ),
        Movie(
            id="m_pop",
            title="Comedy Hit",
            genres=["Comedy"],
            plot="wedding slapstick laugh",
            imdb_rating=9.0,
            imdb_votes=5000,
        ),
        Movie(
            id="m_other",
            title="Drama Indie",
            genres=["Drama"],
            plot="quiet village winter",
            imdb_rating=6.0,
            imdb_votes=50,
        ),
    ]
    train_revs = [Review(id="r1", user_id="u1", movie_id="m_seen", rating=5.0)]
    c_idx = ContentIndex(movies)
    p_idx = PopularityIndex(movies, min_votes=10.0)
    prod = UserRecommenderIndex(c_idx, p_idx, train_revs, top_n=3)
    prod_ids = [r.movie_id for r in prod.get_recommendations("u1", limit=3) or []]
    assert prod_ids == ["m_sim", "m_pop", "m_other"]

    # Evaluar con m_pop como target: debe acertar gracias al relleno popular de producción
    rec = EvalUserRecord(
        user_id="u1",
        target_movie_id="m_pop",
        test_review=Review(id="r_test", user_id="u1", movie_id="m_pop", rating=5.0),
        train_reviews=train_revs,
        split="tune",
    )
    res = evaluate_content_model(movies, [rec], c_idx, k=3, popularity_index=p_idx)
    assert res.hit_rate == pytest.approx(1.0)
    assert res.pop_fill_ratio > 0.0


def test_percentile_rank_midpoint_with_exact_ties() -> None:
    from content_index import ContentIndex
    from evaluate import EvalUserRecord, evaluate_content_model

    # Todas las películas con texto distinto al visto tendrán sim=0.0 (empate exacto)
    movies = [
        Movie(id="m_seen", title="Space Rocket", genres=["Sci-Fi"], plot="rocket orbit"),
        Movie(id="m_tie1", title="Drama One", genres=["Drama"], plot="winter village"),
        Movie(id="m_tie2", title="Comedy Two", genres=["Comedy"], plot="wedding party"),
        Movie(id="m_tie3", title="Horror Three", genres=["Horror"], plot="haunted ghost"),
    ]
    c_idx = ContentIndex(movies)
    rec = EvalUserRecord(
        user_id="u1",
        target_movie_id="m_tie2",
        test_review=Review(id="r_test", user_id="u1", movie_id="m_tie2", rating=5.0),
        train_reviews=[Review(id="r1", user_id="u1", movie_id="m_seen", rating=5.0)],
        split="tune",
    )
    res = evaluate_content_model(movies, [rec], c_idx, k=2)
    # 3 candidatas empatadas en 0.0 -> punto medio = 1 + 0 + 2/2 = 2.0 -> percentil = 0.5
    assert res.mean_percentile == pytest.approx(0.5)
    assert res.hit_rate == pytest.approx(0.0)
