"""Módulo de evaluación offline con partición temporal por usuario y mitades par/impar.

Implementa las decisiones metodológicas N3, N4 y N5 (Etapa E5b):
- Hold-out determinístico de la última reseña positiva original (rating >= 4.0, no imputada).
- Exclusión total de las reseñas retenidas en la construcción de los índices (sin fuga de datos).
- Mínimo de 5 reseñas de entrenamiento para que el usuario sea elegible en las métricas.
- Mitades por paridad determinística de ID:
  - Par ('tune'): ajuste de pesos, factores SVD y decisiones de adopción.
  - Impar ('report'): validación final ciega no vista, evaluada una sola vez en el cierre.
- Comparación pareada de NDCG@10 con error estándar (SE) y umbral de degradación de cobertura.
"""

import argparse
import re
import sys
import time
import zlib
from dataclasses import dataclass
from datetime import datetime, timezone
from profile import build_user_profile_from_reviews
from typing import Any, Literal

import numpy as np
from content_index import ContentIndex
from domain import Movie, Review
from fusion import compute_rrf_single_user
from popularity import PopularityIndex
from scipy.sparse import csr_matrix, vstack
from svd_model import SVDCollaborativeModel
from user_recommender import rank_content_with_popularity_fallback

DEFAULT_K = 10
MIN_TRAIN_REVIEWS = 5
POSITIVE_RATING_THRESHOLD = 4.0
MAX_COVERAGE_DROP_REL = -0.20  # Máxima degradación relativa admisible de Coverage@10 (N5)


def get_user_numeric_id(user_id: str) -> int:
    """Extrae el número de usuario de forma determinística (usr_0001 -> 1).

    Si no contiene dígitos, usa zlib.crc32 para garantizar reproducibilidad
    independiente de PYTHONHASHSEED (N4).
    """
    match = re.search(r"\d+", user_id)
    if match:
        return int(match.group())
    return zlib.crc32(user_id.encode("utf-8"))


def get_user_split(user_id: str) -> str:
    """Asigna 'tune' a usuarios con número par y 'report' a impares (N4)."""
    return "tune" if (get_user_numeric_id(user_id) % 2 == 0) else "report"


@dataclass
class EvalUserRecord:
    user_id: str
    target_movie_id: str
    test_review: Review
    train_reviews: list[Review]
    split: str  # 'tune' o 'report'


def _parse_review_date(raw_date: datetime | str | None) -> datetime | None:
    """Normaliza fechas de reseñas (datetime o ISO string) a datetime UTC."""
    if raw_date is None:
        return None
    if isinstance(raw_date, datetime):
        if raw_date.tzinfo is None:
            return raw_date.replace(tzinfo=timezone.utc)
        return raw_date.astimezone(timezone.utc)
    if isinstance(raw_date, str):
        text = raw_date.strip()
        if not text:
            return None
        normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
        try:
            dt = datetime.fromisoformat(normalized)
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
    return None


def partition_dataset(
    movies: list[Movie],
    reviews: list[Review],
    min_train_reviews: int = MIN_TRAIN_REVIEWS,
    pos_threshold: float = POSITIVE_RATING_THRESHOLD,
) -> tuple[list[Review], list[EvalUserRecord], dict[str, int]]:
    """Genera la partición hold-out temporal estricta con ground truth positivo original (N3).

    Garantiza:
    1. Solo reseñas originales (is_imputed=False) y con rating >= pos_threshold se retienen.
    2. Las fechas se normalizan a UTC; desempate determinístico por hash de (user_id, movie_id).
    3. Solo reseñas estrictamente anteriores a la retenida (o sin fecha) entran al entrenamiento;
       las reseñas posteriores salen también de train_reviews_global para evitar fuga temporal.
    4. Usuarios con menos de min_train_reviews quedan en entrenamiento pero no en test.
    """
    catalog_movie_ids = {m.id for m in movies}
    user_reviews_map: dict[str, list[Review]] = {}
    undated_reviews_count = 0
    for r in reviews:
        if r.movie_id in catalog_movie_ids:
            user_reviews_map.setdefault(r.user_id, []).append(r)
        if _parse_review_date(r.date) is None:
            undated_reviews_count += 1

    held_out_review_ids: set[str] = set()
    excluded_future_review_ids: set[str] = set()
    eval_records: list[EvalUserRecord] = []

    sorted_uids = sorted(user_reviews_map.keys())
    for uid in sorted_uids:
        u_revs = user_reviews_map[uid]
        candidates = [
            r
            for r in u_revs
            if float(r.rating or 0.0) >= pos_threshold and not r.is_imputed
        ]
        if not candidates:
            continue

        def _candidate_sort_key(r: Review) -> tuple[int, float, int]:
            dt = _parse_review_date(r.date)
            crc = zlib.crc32(f"{r.user_id}:{r.movie_id}".encode("utf-8"))
            if dt is None:
                return (0, 0.0, crc)
            return (1, dt.timestamp(), crc)

        candidates.sort(key=_candidate_sort_key, reverse=True)

        target_review = candidates[0]
        target_dt = _parse_review_date(target_review.date)

        user_train: list[Review] = []
        user_future_ids: list[str] = []
        for r in u_revs:
            if r.id == target_review.id:
                continue
            r_dt = _parse_review_date(r.date)
            if target_dt is not None and r_dt is not None and r_dt >= target_dt:
                user_future_ids.append(r.id)
                continue
            user_train.append(r)

        if len(user_train) < min_train_reviews:
            continue

        held_out_review_ids.add(target_review.id)
        excluded_future_review_ids.update(user_future_ids)
        split = get_user_split(uid)
        eval_records.append(
            EvalUserRecord(
                user_id=uid,
                target_movie_id=target_review.movie_id,
                test_review=target_review,
                train_reviews=user_train,
                split=split,
            )
        )

    # Conjunto de entrenamiento global sin reseñas retenidas ni posteriores (EV-2)
    train_reviews_global = [
        r
        for r in reviews
        if r.id not in held_out_review_ids and r.id not in excluded_future_review_ids
    ]

    tune_count = sum(1 for rec in eval_records if rec.split == "tune")
    report_count = sum(1 for rec in eval_records if rec.split == "report")

    stats = {
        "total_users": len(user_reviews_map),
        "eligible_users": len(eval_records),
        "tune_users": tune_count,
        "report_users": report_count,
        "held_out_reviews_count": len(held_out_review_ids),
        "excluded_future_reviews_count": len(excluded_future_review_ids),
        "undated_reviews_count": undated_reviews_count,
        "train_reviews_count": len(train_reviews_global),
    }

    return train_reviews_global, eval_records, stats


def compute_hit_rate(rank: int | None, k: int = DEFAULT_K) -> float:
    """Calcula HitRate@K. Devuelve 1.0 si 1 <= rank <= k, sino 0.0."""
    return 1.0 if (rank is not None and 1 <= rank <= k) else 0.0


def compute_ndcg(rank: int | None, k: int = DEFAULT_K) -> float:
    """Calcula NDCG@K con decaimiento logarítmico: 1 / log2(rank + 1)."""
    return float(1.0 / np.log2(rank + 1)) if (rank is not None and 1 <= rank <= k) else 0.0


def compute_percentile_rank(rank: float | None, n_candidates: int) -> float:
    """Calcula el percentil del positivo retenido: 1 - (rank - 1) / (n_candidates - 1)."""
    if rank is None or n_candidates <= 1 or rank < 1:
        return 0.0
    clamped_rank = min(float(rank), float(n_candidates))
    return float(1.0 - (clamped_rank - 1.0) / (n_candidates - 1))


def compute_bootstrap_ci(
    values: list[float], n_boot: int = 500, seed: int = 42
) -> tuple[float, float]:
    """Calcula intervalo de confianza bootstrap al 95% para la media."""
    if not values:
        return (0.0, 0.0)
    arr = np.asarray(values, dtype=np.float64)
    if len(arr) == 1:
        val = float(arr[0])
        return (val, val)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(arr), size=(n_boot, len(arr)))
    means = arr[indices].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return (float(lo), float(hi))


@dataclass
class ModelEvaluationResult:
    name: str
    hit_rate: float
    ndcg: float
    coverage: float
    ndcg_per_user: list[float]  # Lista alineada por usuario para cálculo pareado
    hits_per_user: list[float]
    recommended_unique_movies: int
    n_users: int
    mean_percentile: float = 0.0
    percentile_ci: tuple[float, float] = (0.0, 0.0)
    pop_fill_ratio: float = 0.0


def evaluate_content_model(
    movies: list[Movie],
    eval_users: list[EvalUserRecord],
    content_index: ContentIndex,
    k: int = DEFAULT_K,
    batch_size: int = 500,
    popularity_index: PopularityIndex | None = None,
) -> ModelEvaluationResult:
    """Evalúa el modelo A+ basado en contenido vectorizado."""
    matrix = content_index.matrix
    if matrix is None or not eval_users:
        return ModelEvaluationResult(
            name="content",
            hit_rate=0.0,
            ndcg=0.0,
            coverage=0.0,
            ndcg_per_user=[],
            hits_per_user=[],
            recommended_unique_movies=0,
            n_users=len(eval_users),
        )

    movie_id_to_idx = content_index.movie_id_to_idx
    idx_to_movie_id = content_index.idx_to_movie_id
    matrix_t = matrix.T.tocsc()
    n_movies = len(movie_id_to_idx)

    hits: list[float] = []
    ndcgs: list[float] = []
    percentiles: list[float] = []
    recommended_movies_set: set[str] = set()
    total_pop_filled = 0
    total_slots = 0

    n_eval = len(eval_users)
    for b_start in range(0, n_eval, batch_size):
        b_end = min(b_start + batch_size, n_eval)
        batch_slice = eval_users[b_start:b_end]

        profile_rows: list[csr_matrix] = []
        active_indices: list[int] = []

        for rel_idx, rec in enumerate(batch_slice):
            _, p_vec = build_user_profile_from_reviews(
                rec.train_reviews,
                matrix,
                movie_id_to_idx,
            )
            if p_vec is not None:
                profile_rows.append(p_vec)
                active_indices.append(rel_idx)

        batch_sim = None
        if profile_rows:
            batch_mat = vstack(profile_rows, format="csr")
            batch_sim = batch_mat.dot(matrix_t).toarray()

        active_ptr = 0
        for rel_idx, rec in enumerate(batch_slice):
            train_seen_ids = set(r.movie_id for r in rec.train_reviews)
            target_id = rec.target_movie_id
            rank: int | None = None
            full_rank: float | None = None
            n_candidates = max(0, n_movies - len(train_seen_ids))

            if rel_idx in active_indices and batch_sim is not None:
                sim_row = batch_sim[active_ptr].copy()
                active_ptr += 1

                for seen_id in train_seen_ids:
                    s_idx = movie_id_to_idx.get(seen_id)
                    if s_idx is not None:
                        sim_row[s_idx] = -1.0

                t_idx = movie_id_to_idx.get(target_id)
                if t_idx is not None and target_id not in train_seen_ids:
                    t_score = sim_row[t_idx]
                    strictly_better = int(np.sum(sim_row > t_score))
                    n_ties = max(0, int(np.sum(sim_row == t_score)) - 1)
                    full_rank = 1.0 + strictly_better + (n_ties / 2.0)
            else:
                sim_row = np.zeros(n_movies, dtype=np.float32)

            content_pairs, pop_pairs = rank_content_with_popularity_fallback(
                sim_row=sim_row,
                seen_ids=train_seen_ids,
                movie_id_to_idx=movie_id_to_idx,
                idx_to_movie_id=idx_to_movie_id,
                popularity_index=popularity_index,
                top_n=k,
            )
            ranked_ids = [idx_to_movie_id[c_idx] for c_idx, _ in content_pairs] + [
                mid for mid, _ in pop_pairs
            ]
            total_pop_filled += len(pop_pairs)
            total_slots += min(k, n_candidates)
            for rank_pos, m_id in enumerate(ranked_ids, start=1):
                recommended_movies_set.add(m_id)
                if m_id == target_id and rank is None:
                    rank = rank_pos

            hits.append(compute_hit_rate(rank, k))
            ndcgs.append(compute_ndcg(rank, k))
            percentiles.append(compute_percentile_rank(full_rank, n_candidates))

    hr_val = float(np.mean(hits)) if hits else 0.0
    ndcg_val = float(np.mean(ndcgs)) if ndcgs else 0.0
    cov_val = (len(recommended_movies_set) / n_movies) if n_movies > 0 else 0.0
    mean_pct = float(np.mean(percentiles)) if percentiles else 0.0
    pct_ci = compute_bootstrap_ci(percentiles)
    pop_fill_ratio = (total_pop_filled / total_slots) if total_slots > 0 else 0.0

    return ModelEvaluationResult(
        name="content",
        hit_rate=hr_val,
        ndcg=ndcg_val,
        coverage=cov_val,
        ndcg_per_user=ndcgs,
        hits_per_user=hits,
        recommended_unique_movies=len(recommended_movies_set),
        n_users=len(eval_users),
        mean_percentile=mean_pct,
        percentile_ci=pct_ci,
        pop_fill_ratio=pop_fill_ratio,
    )


def evaluate_popularity_model(
    movies: list[Movie],
    eval_users: list[EvalUserRecord],
    popularity_index: PopularityIndex,
    k: int = DEFAULT_K,
) -> ModelEvaluationResult:
    """Evalúa el baseline de popularidad bayesiana."""
    n_movies = len(movies)
    all_movie_ids_set = {m.id for m in movies}
    top_pop_all = [m_id for m_id, _ in popularity_index.get_top_popular(limit=n_movies)]
    top_pop_pos = {mid: idx for idx, mid in enumerate(top_pop_all)}
    hits: list[float] = []
    ndcgs: list[float] = []
    percentiles: list[float] = []
    recommended_movies_set: set[str] = set()

    for rec in eval_users:
        train_seen_ids = set(r.movie_id for r in rec.train_reviews)
        target_id = rec.target_movie_id
        user_top = [mid for mid in top_pop_all if mid not in train_seen_ids][:k]
        for mid in user_top:
            recommended_movies_set.add(mid)

        rank = (user_top.index(target_id) + 1) if target_id in user_top else None
        n_candidates = len(all_movie_ids_set - train_seen_ids)
        if rank is not None:
            full_rank: int | None = rank
        elif target_id in top_pop_pos and target_id not in train_seen_ids:
            target_idx = top_pop_pos[target_id]
            full_rank = (
                sum(1 for mid in top_pop_all[:target_idx] if mid not in train_seen_ids) + 1
            )
        else:
            full_rank = None

        hits.append(compute_hit_rate(rank, k))
        ndcgs.append(compute_ndcg(rank, k))
        percentiles.append(compute_percentile_rank(full_rank, n_candidates))

    hr_val = float(np.mean(hits)) if hits else 0.0
    ndcg_val = float(np.mean(ndcgs)) if ndcgs else 0.0
    cov_val = (len(recommended_movies_set) / n_movies) if n_movies > 0 else 0.0
    mean_pct = float(np.mean(percentiles)) if percentiles else 0.0
    pct_ci = compute_bootstrap_ci(percentiles)

    return ModelEvaluationResult(
        name="popularity",
        hit_rate=hr_val,
        ndcg=ndcg_val,
        coverage=cov_val,
        ndcg_per_user=ndcgs,
        hits_per_user=hits,
        recommended_unique_movies=len(recommended_movies_set),
        n_users=len(eval_users),
        mean_percentile=mean_pct,
        percentile_ci=pct_ci,
    )


def evaluate_random_model(
    movies: list[Movie],
    eval_users: list[EvalUserRecord],
    k: int = DEFAULT_K,
) -> ModelEvaluationResult:
    """Evalúa el baseline aleatorio con desempate determinístico."""
    all_movie_ids = [m.id for m in movies]
    n_movies = len(all_movie_ids)
    hits: list[float] = []
    ndcgs: list[float] = []
    percentiles: list[float] = []
    recommended_movies_set: set[str] = set()

    for rec in eval_users:
        train_seen_ids = set(r.movie_id for r in rec.train_reviews)
        target_id = rec.target_movie_id
        unseen = [mid for mid in all_movie_ids if mid not in train_seen_ids]

        # Muestreo determinístico por CRC32
        seed_val = zlib.crc32(f"rnd:{rec.user_id}".encode("utf-8"))
        rng = np.random.default_rng(seed_val)
        if len(unseen) >= k:
            user_top = list(rng.choice(unseen, size=k, replace=False))
        else:
            user_top = unseen

        for mid in user_top:
            recommended_movies_set.add(mid)

        rank = (user_top.index(target_id) + 1) if target_id in user_top else None
        n_candidates = len(unseen)
        if rank is not None:
            full_rank: int | None = rank
        elif target_id in unseen and n_candidates > len(user_top):
            seed_pct = zlib.crc32(f"rnd_pct:{rec.user_id}".encode("utf-8"))
            rng_pct = np.random.default_rng(seed_pct)
            full_rank = int(rng_pct.integers(len(user_top) + 1, n_candidates + 1))
        else:
            full_rank = None

        hits.append(compute_hit_rate(rank, k))
        ndcgs.append(compute_ndcg(rank, k))
        percentiles.append(compute_percentile_rank(full_rank, n_candidates))

    hr_val = float(np.mean(hits)) if hits else 0.0
    ndcg_val = float(np.mean(ndcgs)) if ndcgs else 0.0
    cov_val = (len(recommended_movies_set) / n_movies) if n_movies > 0 else 0.0
    mean_pct = float(np.mean(percentiles)) if percentiles else 0.0
    pct_ci = compute_bootstrap_ci(percentiles)

    return ModelEvaluationResult(
        name="random",
        hit_rate=hr_val,
        ndcg=ndcg_val,
        coverage=cov_val,
        ndcg_per_user=ndcgs,
        hits_per_user=hits,
        recommended_unique_movies=len(recommended_movies_set),
        n_users=len(eval_users),
        mean_percentile=mean_pct,
        percentile_ci=pct_ci,
    )


def evaluate_rrf_model(
    movies: list[Movie],
    eval_users: list[EvalUserRecord],
    content_index: ContentIndex,
    popularity_index: PopularityIndex,
    w_content: float = 1.0,
    w_popularity: float = 0.0,
    k: int = DEFAULT_K,
    batch_size: int = 500,
) -> ModelEvaluationResult:
    """Evalúa el recomendador híbrido RRF fusionando contenido y popularidad (N6)."""
    matrix = content_index.matrix
    if matrix is None or not eval_users:
        return ModelEvaluationResult(
            name=f"rrf_pop_{w_popularity}",
            hit_rate=0.0,
            ndcg=0.0,
            coverage=0.0,
            ndcg_per_user=[],
            hits_per_user=[],
            recommended_unique_movies=0,
            n_users=len(eval_users),
        )

    movie_id_to_idx = content_index.movie_id_to_idx
    idx_to_movie_id = content_index.idx_to_movie_id
    matrix_t = matrix.T.tocsc()
    n_movies = len(movie_id_to_idx)

    hits: list[float] = []
    ndcgs: list[float] = []
    recommended_movies_set: set[str] = set()

    n_eval = len(eval_users)
    for b_start in range(0, n_eval, batch_size):
        b_end = min(b_start + batch_size, n_eval)
        batch_slice = eval_users[b_start:b_end]

        profile_rows: list[csr_matrix] = []
        active_indices: list[int] = []

        for rel_idx, rec in enumerate(batch_slice):
            _, p_vec = build_user_profile_from_reviews(
                rec.train_reviews,
                matrix,
                movie_id_to_idx,
            )
            if p_vec is not None:
                profile_rows.append(p_vec)
                active_indices.append(rel_idx)

        batch_sim = None
        if profile_rows:
            batch_mat = vstack(profile_rows, format="csr")
            batch_sim = batch_mat.dot(matrix_t).toarray()

        active_ptr = 0
        for rel_idx, rec in enumerate(batch_slice):
            train_seen_ids = set(r.movie_id for r in rec.train_reviews)
            target_id = rec.target_movie_id

            unseen_indices = [
                idx for idx in range(n_movies)
                if idx_to_movie_id[idx] not in train_seen_ids
            ]
            unseen_ids = [idx_to_movie_id[idx] for idx in unseen_indices]

            if rel_idx in active_indices and batch_sim is not None:
                sim_row = batch_sim[active_ptr]
                active_ptr += 1
                c_scores = sim_row[unseen_indices]
            else:
                c_scores = np.zeros(len(unseen_indices), dtype=np.float32)

            p_scores = np.array(
                [popularity_index.scores.get(mid, 0.0) for mid in unseen_ids],
                dtype=np.float32,
            )

            user_weights = {"content": w_content, "popularity": w_popularity}
            if np.all(c_scores <= 0.0) and w_content > 0.0:
                user_weights = {"content": 0.0, "popularity": max(1.0, w_popularity)}

            fused = compute_rrf_single_user(
                unseen_movie_ids=unseen_ids,
                scores_by_source={"content": c_scores, "popularity": p_scores},
                weights=user_weights,
                k=60,
            )

            user_top = [mid for mid, _ in fused[:k]]
            for mid in user_top:
                recommended_movies_set.add(mid)

            rank = (user_top.index(target_id) + 1) if target_id in user_top else None
            hits.append(compute_hit_rate(rank, k))
            ndcgs.append(compute_ndcg(rank, k))

    hr_val = float(np.mean(hits)) if hits else 0.0
    ndcg_val = float(np.mean(ndcgs)) if ndcgs else 0.0
    cov_val = (len(recommended_movies_set) / n_movies) if n_movies > 0 else 0.0

    return ModelEvaluationResult(
        name=f"rrf_pop_{w_popularity}",
        hit_rate=hr_val,
        ndcg=ndcg_val,
        coverage=cov_val,
        ndcg_per_user=ndcgs,
        hits_per_user=hits,
        recommended_unique_movies=len(recommended_movies_set),
        n_users=n_eval,
    )


def compute_paired_comparison(
    candidate: ModelEvaluationResult,
    baseline: ModelEvaluationResult,
    max_cov_drop_rel: float = MAX_COVERAGE_DROP_REL,
) -> dict[str, Any]:
    """Calcula la diferencia pareada de NDCG@10 con error estándar (SE) y decisión (N5)."""
    assert len(candidate.ndcg_per_user) == len(baseline.ndcg_per_user)
    n = len(candidate.ndcg_per_user)
    if n == 0:
        return {
            "delta_mean": 0.0,
            "se": 0.0,
            "t_stat": 0.0,
            "coverage_diff_rel": 0.0,
            "verdict": "SIN DATOS",
        }

    deltas = np.array(candidate.ndcg_per_user) - np.array(baseline.ndcg_per_user)
    delta_mean = float(np.mean(deltas))
    delta_std = float(np.std(deltas, ddof=1)) if n > 1 else 0.0
    se = (delta_std / np.sqrt(n)) if n > 0 else 0.0
    t_stat = (delta_mean / se) if se > 0 else 0.0

    # Cambio relativo de cobertura respecto del baseline
    if baseline.coverage > 0:
        cov_diff_rel = (candidate.coverage - baseline.coverage) / baseline.coverage
    else:
        cov_diff_rel = 0.0

    # Criterio N5:
    # >= 2 SE y cobertura >= -20% -> ADOPTABLE
    # 1 SE <= delta < 2 SE y cobertura >= -20% -> INCONCLUSO (decisión en aprobación)
    # delta < 1 SE o caída severa de cobertura -> DESCARTABLE
    if cov_diff_rel < max_cov_drop_rel:
        verdict = f"NO ADOPTABLE (Degradación de cobertura: {cov_diff_rel*100:.1f}%)"
    elif delta_mean >= 2.0 * se and delta_mean > 0:
        verdict = f"ADOPTABLE (Δ >= 2 SE, t={t_stat:.2f})"
    elif delta_mean >= 1.0 * se and delta_mean > 0:
        verdict = f"INCONCLUSO (1 SE <= Δ < 2 SE, t={t_stat:.2f})"
    else:
        verdict = f"NO ADOPTABLE (Sin mejora significativa, t={t_stat:.2f})"

    return {
        "delta_mean": delta_mean,
        "delta_std": delta_std,
        "se": se,
        "t_stat": t_stat,
        "coverage_diff_rel": cov_diff_rel,
        "verdict": verdict,
    }


def format_protocol_markdown(
    tune_results: dict[str, ModelEvaluationResult],
    stats: dict[str, int],
    report_results: dict[str, ModelEvaluationResult] | None = None,
    k: int = DEFAULT_K,
) -> str:
    """Genera la tabla Markdown formal del nuevo protocolo de evaluación."""
    lines = [
        f"### Resultados del Protocolo de Evaluación Offline (Hold-Out Temporal @ {k})",
        "",
        (
            f"**Población total de usuarios:** {stats['total_users']:,} | "
            f"**Usuarios elegibles (>= 5 train):** {stats['eligible_users']:,} | "
            f"**Reseñas retenidas (ground truth):** {stats['held_out_reviews_count']:,}"
        ),
        (
            f"- **Mitad de Ajuste / Tune (IDs pares):** {stats['tune_users']:,} usuarios "
            "(utilizada para decidir y ajustar pesos)"
        ),
    ]

    if report_results:
        lines.append(
            f"- **Mitad de Reporte / Test (IDs impares):** {stats['report_users']:,} usuarios "
            "(evaluación final no vista)"
        )
    else:
        lines.append(
            f"- **Mitad de Reporte / Test (IDs impares):** {stats['report_users']:,} usuarios "
            "*(RESERVADA CVR - se mantiene no vista hasta Commit 7)*"
        )

    lines.extend([
        "",
        "#### 1. Resultados en la Mitad de Ajuste (Pares / Tune)",
        "",
        (
            f"| Modelo / Estrategia | HitRate@{k} | NDCG@{k} | Coverage@{k} | "
            "Películas Únicas | Relleno Pop. | Percentil medio (IC 95%) |"
        ),
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for key in ["content", "popularity", "random"]:
        if key in tune_results:
            res = tune_results[key]
            pct_str = (
                f"{res.mean_percentile:.4f} "
                f"[{res.percentile_ci[0]:.4f}, {res.percentile_ci[1]:.4f}]"
            )
            fill_str = f"{res.pop_fill_ratio * 100:.1f}%" if key == "content" else "—"
            lines.append(
                f"| **{res.name.capitalize()}** | {res.hit_rate:.4f} | "
                f"{res.ndcg:.4f} | {res.coverage:.4f} | "
                f"{res.recommended_unique_movies:,} | {fill_str} | {pct_str} |"
            )

    # Comparación pareada de Contenido vs Popularidad sobre Tune
    if "content" in tune_results and "popularity" in tune_results:
        c_vs_p = compute_paired_comparison(tune_results["content"], tune_results["popularity"])
        lines.extend([
            "",
            "**Comparación pareada A+ (Contenido) vs Baseline (Popularidad) en Mitad Par:**",
            f"- $\\bar{{\\Delta}}\\text{{ NDCG@10}} = {c_vs_p['delta_mean']:+.6f}$ "
            f"($SE = {c_vs_p['se']:.6f}$, $t = {c_vs_p['t_stat']:.2f}$)",
            f"- Cambio relativo en cobertura: {c_vs_p['coverage_diff_rel']*100:+.1f}%",
            f"- **Dictamen N5:** `{c_vs_p['verdict']}`",
        ])

    if report_results:
        lines.extend([
            "",
            "#### 2. Confirmación en la Mitad de Reporte (Impares / Test)",
            "",
            (
                f"| Modelo / Estrategia | HitRate@{k} | NDCG@{k} | Coverage@{k} | "
                "Películas Únicas | Relleno Pop. | Percentil medio (IC 95%) |"
            ),
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for key in ["content", "popularity", "random"]:
            if key in report_results:
                res = report_results[key]
                pct_str = (
                    f"{res.mean_percentile:.4f} "
                    f"[{res.percentile_ci[0]:.4f}, {res.percentile_ci[1]:.4f}]"
                )
                fill_str = f"{res.pop_fill_ratio * 100:.1f}%" if key == "content" else "—"
                lines.append(
                    f"| **{res.name.capitalize()}** | {res.hit_rate:.4f} | "
                    f"{res.ndcg:.4f} | {res.coverage:.4f} | "
                    f"{res.recommended_unique_movies:,} | {fill_str} | {pct_str} |"
                )

    return "\n".join(lines)


def run_rrf_grid_search(
    movies: list[Movie],
    tune_users: list[EvalUserRecord],
    content_index: ContentIndex,
    popularity_index: PopularityIndex,
    k: int = DEFAULT_K,
) -> None:
    """Ejecuta la grilla de pesos w_pop sobre la mitad par según N6."""
    w_pop_values = [0.0, 0.05, 0.1, 0.25, 0.5, 1.0]
    print("\n### Grilla de Evaluación RRF (Contenido + Popularidad) sobre Mitad Par (N6)")
    print(f"Población evaluada: {len(tune_users)} usuarios | k={k} | w_content=1.0 fijo\n")
    print(
        "| w_pop | HitRate@10 | NDCG@10 | Coverage@10 | Películas | "
        "Δ NDCG (vs A+) | SE | t-stat | Δ Cov % | Dictamen N5 |"
    )
    print(
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |"
    )

    baseline_res = evaluate_rrf_model(
        movies,
        tune_users,
        content_index,
        popularity_index,
        w_content=1.0,
        w_popularity=0.0,
        k=k,
    )

    for w_pop in w_pop_values:
        if w_pop == 0.0:
            res = baseline_res
            comp = compute_paired_comparison(res, baseline_res)
        else:
            res = evaluate_rrf_model(
                movies,
                tune_users,
                content_index,
                popularity_index,
                w_content=1.0,
                w_popularity=w_pop,
                k=k,
            )
            comp = compute_paired_comparison(res, baseline_res)

        print(
            f"| {w_pop:.2f} | {res.hit_rate:.4f} | {res.ndcg:.4f} | {res.coverage:.4f} | "
            f"{res.recommended_unique_movies:,} | {comp['delta_mean']:+.6f} | "
            f"{comp['se']:.6f} | {comp['t_stat']:+.2f} | {comp['coverage_diff_rel']*100:+.1f}% | "
            f"{comp['verdict']} |"
        )


def run_review_soup_grid_search(
    movies: list[Movie],
    train_reviews: list[Review],
    tune_users: list[EvalUserRecord],
    k: int = DEFAULT_K,
) -> dict[float, ModelEvaluationResult]:
    """Ejecuta la grilla de pesos w_reviews sobre la mitad par según N8."""
    w_rev_values = [0.0, 0.2, 0.5, 1.0]
    print("\n### Grilla de Evaluación Review Soup (Decisión N8) sobre Mitad Par")
    print(f"Población evaluada: {len(tune_users)} usuarios | k={k} | w_meta=1.0 fijo\n")
    print(
        "| w_reviews | HitRate@10 | NDCG@10 | Coverage@10 | Películas | "
        "Δ NDCG (vs Baseline) | SE | t-stat | Δ Cov % | Tiempo Build | Dictamen N5 |"
    )
    print(
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |"
    )

    results: dict[float, ModelEvaluationResult] = {}
    baseline_res: ModelEvaluationResult | None = None

    for w_rev in w_rev_values:
        t0_b = time.perf_counter()
        c_index = ContentIndex(
            movies=movies,
            reviews=train_reviews,
            w_reviews=w_rev,
            w_meta=1.0,
        )
        build_time = time.perf_counter() - t0_b

        res = evaluate_content_model(movies, tune_users, c_index, k=k)
        results[w_rev] = res

        if w_rev == 0.0:
            baseline_res = res
            comp = compute_paired_comparison(res, baseline_res)
        else:
            assert baseline_res is not None
            comp = compute_paired_comparison(res, baseline_res)

        print(
            f"| {w_rev:.1f} | {res.hit_rate:.4f} | {res.ndcg:.4f} | {res.coverage:.4f} | "
            f"{res.recommended_unique_movies:,} | {comp['delta_mean']:+.6f} | "
            f"{comp['se']:.6f} | {comp['t_stat']:+.2f} | {comp['coverage_diff_rel']*100:+.1f}% | "
            f"{build_time:.2f}s | {comp['verdict']} |"
        )

    return results


def evaluate_svd_model(
    movies: list[Movie],
    eval_users: list[EvalUserRecord],
    svd_model: SVDCollaborativeModel,
    popularity_index: PopularityIndex,
    k: int = DEFAULT_K,
) -> ModelEvaluationResult:
    """Evalúa la fuente SVD aislada con fallback popular para usuarios/películas no cubiertos."""
    n_movies = len(movies)
    hits: list[float] = []
    ndcgs: list[float] = []
    percentiles: list[float] = []
    recommended_movies_set: set[str] = set()

    for rec in eval_users:
        # Excluir de candidatos todas las películas vistas por el usuario (originales + imputadas)
        train_seen_ids = set(r.movie_id for r in rec.train_reviews)
        target_id = rec.target_movie_id
        unseen_ids = [m.id for m in movies if m.id not in train_seen_ids]

        svd_scores = svd_model.score_single_user(rec.train_reviews, unseen_ids)
        valid_mask = ~np.isnan(svd_scores)
        n_valid = int(np.sum(valid_mask))

        if n_valid > 0:
            valid_indices = np.where(valid_mask)[0]
            v_scores = svd_scores[valid_indices]
            v_ids = [unseen_ids[idx] for idx in valid_indices]
            order = np.lexsort((v_ids, -v_scores))
            top_svd = [v_ids[idx] for idx in order[:k]]
        else:
            top_svd = []

        if len(top_svd) < k:
            already = train_seen_ids.union(set(top_svd))
            pop_fill = [
                mid
                for mid, _ in popularity_index.get_top_popular(limit=k * 2, exclude_ids=already)
            ]
            needed = k - len(top_svd)
            top_svd.extend(pop_fill[:needed])

        user_top = top_svd[:k]
        for mid in user_top:
            recommended_movies_set.add(mid)

        rank = (user_top.index(target_id) + 1) if target_id in user_top else None
        n_candidates = len(unseen_ids)
        if rank is not None:
            full_rank: int | None = rank
        elif n_valid > 0 and target_id in v_ids:
            ranked_v_ids = [v_ids[idx] for idx in order]
            full_rank = ranked_v_ids.index(target_id) + 1
        elif target_id in unseen_ids:
            already = train_seen_ids | (set(v_ids) if n_valid > 0 else set())
            pop_rest = [
                mid
                for mid, _ in popularity_index.get_top_popular(limit=n_movies, exclude_ids=already)
            ]
            if target_id in pop_rest:
                full_rank = n_valid + pop_rest.index(target_id) + 1
            else:
                full_rank = None
        else:
            full_rank = None

        hits.append(compute_hit_rate(rank, k))
        ndcgs.append(compute_ndcg(rank, k))
        percentiles.append(compute_percentile_rank(full_rank, n_candidates))

    hr_val = float(np.mean(hits)) if hits else 0.0
    ndcg_val = float(np.mean(ndcgs)) if ndcgs else 0.0
    cov_val = (len(recommended_movies_set) / n_movies) if n_movies > 0 else 0.0
    mean_pct = float(np.mean(percentiles)) if percentiles else 0.0
    pct_ci = compute_bootstrap_ci(percentiles)

    return ModelEvaluationResult(
        name=f"svd_{svd_model.variant}_k{svd_model.n_factors}",
        hit_rate=hr_val,
        ndcg=ndcg_val,
        coverage=cov_val,
        ndcg_per_user=ndcgs,
        hits_per_user=hits,
        recommended_unique_movies=len(recommended_movies_set),
        n_users=len(eval_users),
        mean_percentile=mean_pct,
        percentile_ci=pct_ci,
    )


def evaluate_content_svd_fusion(
    movies: list[Movie],
    eval_users: list[EvalUserRecord],
    content_index: ContentIndex,
    svd_model: SVDCollaborativeModel,
    w_content: float = 1.0,
    w_svd: float = 1.0,
    k: int = DEFAULT_K,
    batch_size: int = 500,
) -> ModelEvaluationResult:
    """Evalúa la fusión RRF de Contenido y SVD con pesos iguales a 1 (Paso 2 de N7)."""
    matrix = content_index.matrix
    if matrix is None or not eval_users:
        return ModelEvaluationResult(
            name=f"fusion_c{w_content}_svd{w_svd}",
            hit_rate=0.0,
            ndcg=0.0,
            coverage=0.0,
            ndcg_per_user=[],
            hits_per_user=[],
            recommended_unique_movies=0,
            n_users=len(eval_users),
        )

    movie_id_to_idx = content_index.movie_id_to_idx
    idx_to_movie_id = content_index.idx_to_movie_id
    matrix_t = matrix.T.tocsc()
    n_movies = len(movie_id_to_idx)

    hits: list[float] = []
    ndcgs: list[float] = []
    recommended_movies_set: set[str] = set()

    n_eval = len(eval_users)
    for b_start in range(0, n_eval, batch_size):
        b_end = min(b_start + batch_size, n_eval)
        batch_slice = eval_users[b_start:b_end]

        profile_rows: list[csr_matrix] = []
        active_indices: list[int] = []

        for rel_idx, rec in enumerate(batch_slice):
            _, p_vec = build_user_profile_from_reviews(
                rec.train_reviews,
                matrix,
                movie_id_to_idx,
            )
            if p_vec is not None:
                profile_rows.append(p_vec)
                active_indices.append(rel_idx)

        batch_sim = None
        if profile_rows:
            batch_mat = vstack(profile_rows, format="csr")
            batch_sim = batch_mat.dot(matrix_t).toarray()

        active_ptr = 0
        for rel_idx, rec in enumerate(batch_slice):
            train_seen_ids = set(r.movie_id for r in rec.train_reviews)
            target_id = rec.target_movie_id

            unseen_indices = [
                idx for idx in range(n_movies)
                if idx_to_movie_id[idx] not in train_seen_ids
            ]
            unseen_ids = [idx_to_movie_id[idx] for idx in unseen_indices]

            if rel_idx in active_indices and batch_sim is not None:
                sim_row = batch_sim[active_ptr]
                active_ptr += 1
                c_scores = sim_row[unseen_indices]
            else:
                c_scores = np.zeros(len(unseen_indices), dtype=np.float32)

            # Puntuación colaborativa SVD para películas no vistas
            svd_scores = svd_model.score_single_user(rec.train_reviews, unseen_ids)

            scores_dict = {"content": c_scores, "svd": svd_scores}
            weights_dict = {"content": w_content, "svd": w_svd}

            fused = compute_rrf_single_user(
                unseen_movie_ids=unseen_ids,
                scores_by_source=scores_dict,
                weights=weights_dict,
                k=60,
            )

            user_top = [mid for mid, _ in fused[:k]]
            for mid in user_top:
                recommended_movies_set.add(mid)

            rank = (user_top.index(target_id) + 1) if target_id in user_top else None
            hits.append(compute_hit_rate(rank, k))
            ndcgs.append(compute_ndcg(rank, k))

    hr_val = float(np.mean(hits)) if hits else 0.0
    ndcg_val = float(np.mean(ndcgs)) if ndcgs else 0.0
    cov_val = (len(recommended_movies_set) / n_movies) if n_movies > 0 else 0.0

    return ModelEvaluationResult(
        name=f"fusion_c{w_content}_svd{w_svd}",
        hit_rate=hr_val,
        ndcg=ndcg_val,
        coverage=cov_val,
        ndcg_per_user=ndcgs,
        hits_per_user=hits,
        recommended_unique_movies=len(recommended_movies_set),
        n_users=n_eval,
    )


def run_svd_selection_and_adoption(
    movies: list[Movie],
    train_reviews: list[Review],
    tune_users: list[EvalUserRecord],
    content_index: ContentIndex,
    popularity_index: PopularityIndex,
    k: int = DEFAULT_K,
) -> None:
    """Ejecuta los dos pasos metodológicos de N7: selección aislada y adopción en fusión."""
    variants: list[Literal["centered", "binarized"]] = ["centered", "binarized"]
    factor_options = [10, 20, 50]

    baseline_content = evaluate_content_model(movies, tune_users, content_index, k=k)
    baseline_pop = evaluate_popularity_model(movies, tune_users, popularity_index, k=k)

    print("\n### Paso 1: Selección de Variante y Factores de PureSVD Aislado (Mitad Par)")
    print(f"Población evaluada: {len(tune_users)} usuarios | k={k}\n")
    print(
        "| Variante | k | HitRate@10 | NDCG@10 | Coverage@10 | Películas | "
        "Δ vs Contenido | t (vs C) | Δ vs Pop | t (vs Pop) | Tiempo Fit |"
    )
    print(
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |"
    )

    best_model: SVDCollaborativeModel | None = None
    best_ndcg = -1.0
    best_variant = ""
    best_k = 0

    for var in variants:
        for n_fact in factor_options:
            t0 = time.perf_counter()
            model = SVDCollaborativeModel(
                variant=var,
                n_factors=n_fact,
                random_state=42,
            )
            model.fit(movies, train_reviews)
            fit_time = time.perf_counter() - t0

            res = evaluate_svd_model(movies, tune_users, model, popularity_index, k=k)
            comp_c = compute_paired_comparison(res, baseline_content)
            comp_p = compute_paired_comparison(res, baseline_pop)

            print(
                f"| {var} | {n_fact} | {res.hit_rate:.4f} | {res.ndcg:.4f} | "
                f"{res.coverage:.4f} | {res.recommended_unique_movies:,} | "
                f"{comp_c['delta_mean']:+.6f} | {comp_c['t_stat']:+.2f} | "
                f"{comp_p['delta_mean']:+.6f} | {comp_p['t_stat']:+.2f} | {fit_time:.2f}s |"
            )

            if res.ndcg > best_ndcg:
                best_ndcg = res.ndcg
                best_model = model
                best_variant = var
                best_k = n_fact

    print(
        f"\n--> Configuración ganadora aislada: {best_variant} con k={best_k} "
        f"(NDCG@10 = {best_ndcg:.4f})"
    )

    # Paso 2: Incorporación a la fusión con w_content = 1 y w_svd = 1
    assert best_model is not None
    print(
        "\n### Paso 2: Incorporación a la Fusión RRF (w_content=1.0, w_svd=1.0) "
        "vs Baseline (Commit 5)"
    )
    res_fusion = evaluate_content_svd_fusion(
        movies,
        tune_users,
        content_index,
        best_model,
        w_content=1.0,
        w_svd=1.0,
        k=k,
    )
    comp_f = compute_paired_comparison(res_fusion, baseline_content)

    print(
        f"- HitRate@10: {res_fusion.hit_rate:.4f}\n"
        f"- NDCG@10: {res_fusion.ndcg:.4f}\n"
        f"- Coverage@10: {res_fusion.coverage:.4f} "
        f"({res_fusion.recommended_unique_movies:,} películas)\n"
        f"- $\\bar{{\\Delta}}\\text{{ NDCG@10}}: {comp_f['delta_mean']:+.6f}$ "
        f"(SE = {comp_f['se']:.6f}, t = {comp_f['t_stat']:.2f})\n"
        f"- Cambio relativo en cobertura: {comp_f['coverage_diff_rel']*100:+.1f}%\n"
        f"- **Dictamen N5:** `{comp_f['verdict']}`"
    )


def run_evaluation(
    k: int = DEFAULT_K,
    include_report: bool = False,
    force_offline: bool = False,
    run_rrf_grid: bool = False,
    run_soup_grid: bool = False,
    run_svd_grid: bool = False,
) -> int:
    """Ejecuta el protocolo de evaluación completo."""
    t0 = time.perf_counter()
    movies: list[Movie] = []
    reviews: list[Review] = []

    # 1. Cargar datos
    if not force_offline:
        try:
            from loader import DataLoader

            loader = DataLoader(page_size=500, max_retries=1, retry_delay=0.1)
            movies, reviews = loader.load_all()
        except Exception:
            from diagnostics import load_dataset_offline

            movies, reviews = load_dataset_offline()
    else:
        from diagnostics import load_dataset_offline

        movies, reviews = load_dataset_offline()

    # 2. Generar partición estricta N3 / N4
    train_reviews, eval_records, stats = partition_dataset(movies, reviews)

    # 3. Construir índices EXCLUSIVAMENTE con el conjunto de entrenamiento (N3: cero fuga)
    content_index = ContentIndex(movies, reviews=train_reviews, w_reviews=0.0)
    popularity_index = PopularityIndex(movies)

    # 4. Filtrar usuarios para la mitad par (ajuste / tune)
    tune_users = [rec for rec in eval_records if rec.split == "tune"]
    report_users = [rec for rec in eval_records if rec.split == "report"]

    if run_rrf_grid:
        run_rrf_grid_search(movies, tune_users, content_index, popularity_index, k=k)

    if run_soup_grid:
        run_review_soup_grid_search(movies, train_reviews, tune_users, k=k)

    if run_svd_grid:
        run_svd_selection_and_adoption(
            movies, train_reviews, tune_users, content_index, popularity_index, k=k
        )

    # 5. Evaluar modelos sobre la mitad par
    tune_results: dict[str, ModelEvaluationResult] = {
        "content": evaluate_content_model(
            movies, tune_users, content_index, k=k, popularity_index=popularity_index
        ),
        "popularity": evaluate_popularity_model(movies, tune_users, popularity_index, k=k),
        "random": evaluate_random_model(movies, tune_users, k=k),
    }

    report_results: dict[str, ModelEvaluationResult] | None = None
    if include_report:
        report_results = {
            "content": evaluate_content_model(
                movies, report_users, content_index, k=k, popularity_index=popularity_index
            ),
            "popularity": evaluate_popularity_model(movies, report_users, popularity_index, k=k),
            "random": evaluate_random_model(movies, report_users, k=k),
        }

    report_md = format_protocol_markdown(
        tune_results=tune_results,
        stats=stats,
        report_results=report_results,
        k=k,
    )

    elapsed = time.perf_counter() - t0
    print("\n" + report_md)
    print(f"\nEvaluación finalizada en {elapsed:.2f}s.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Protocolo de evaluación offline del recomendador (E5b)."
    )
    parser.add_argument("--k", type=int, default=DEFAULT_K, help="Parámetro top-K (default: 10)")
    parser.add_argument(
        "--report",
        action="store_true",
        help="Evaluar también la mitad de reporte/test (reservada para Commit 7)",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Cargar datos directamente desde archivos comprimidos sin data-reader",
    )
    parser.add_argument(
        "--rrf-grid",
        action="store_true",
        help="Ejecutar grilla de evaluación RRF (Contenido + Popularidad) (N6)",
    )
    parser.add_argument(
        "--soup-grid",
        action="store_true",
        help="Ejecutar grilla de evaluación Review Soup (N8)",
    )
    parser.add_argument(
        "--svd-grid",
        action="store_true",
        help="Ejecutar selección aislada y adopción de PureSVD (N7)",
    )
    args = parser.parse_args()

    sys.exit(
        run_evaluation(
            k=args.k,
            include_report=args.report,
            force_offline=args.offline,
            run_rrf_grid=args.rrf_grid,
            run_soup_grid=args.soup_grid,
            run_svd_grid=args.svd_grid,
        )
    )


if __name__ == "__main__":
    main()
