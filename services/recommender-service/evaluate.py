import random
import time

import numpy as np
from content_index import ContentIndex
from domain import Movie, Review
from loader import DataLoader
from popularity import PopularityIndex
from scipy.sparse import csr_matrix, vstack
from sklearn.preprocessing import normalize

EVAL_SEED = 42
DEFAULT_K = 10
MIN_POSITIVE_REVIEWS = 2
POSITIVE_RATING_THRESHOLD = 4.0


def compute_hit_rate(rank: int | None, k: int = DEFAULT_K) -> float:
    """Calcula HitRate@K. Devuelve 1.0 si rank <= k (1-indexed), sino 0.0."""
    if rank is not None and 1 <= rank <= k:
        return 1.0
    return 0.0


def compute_ndcg(rank: int | None, k: int = DEFAULT_K) -> float:
    """Calcula NDCG@K con decaimiento logarítmico: 1 / log2(rank + 1)."""
    if rank is not None and 1 <= rank <= k:
        return float(1.0 / np.log2(rank + 1))
    return 0.0


def evaluate_offline(
    movies: list[Movie],
    reviews: list[Review],
    k: int = DEFAULT_K,
    seed: int = EVAL_SEED,
    min_pos_reviews: int = MIN_POSITIVE_REVIEWS,
    pos_threshold: float = POSITIVE_RATING_THRESHOLD,
) -> tuple[dict[str, dict[str, float]], int]:
    """Ejecuta el protocolo Leave-One-Out offline para Contenido (A+), Popularidad y Aleatorio."""
    content_index = ContentIndex(movies)
    popularity_index = PopularityIndex(movies)
    matrix = content_index.matrix

    if matrix is None or not movies or not reviews:
        empty_res = {"hit_rate": 0.0, "ndcg": 0.0}
        return {"content": empty_res, "popularity": empty_res, "random": empty_res}, 0

    movie_id_to_idx = content_index.movie_id_to_idx
    idx_to_movie_id = content_index.idx_to_movie_id
    matrix_t = matrix.T.tocsc()
    all_movie_ids = list(movie_id_to_idx.keys())
    n_movies = len(all_movie_ids)

    # 1. Agrupar reseñas válidas por usuario
    user_reviews: dict[str, list[Review]] = {}
    for r in reviews:
        if r.rating is not None and r.movie_id in movie_id_to_idx:
            user_reviews.setdefault(r.user_id, []).append(r)

    # 2. Filtrar usuarios con suficientes reseñas positivas para el protocolo
    eval_users: list[tuple[str, list[Review], Review, list[Review]]] = []
    sorted_uids = sorted(user_reviews.keys())

    for idx, uid in enumerate(sorted_uids):
        u_revs = user_reviews[uid]
        pos_revs = [r for r in u_revs if float(r.rating or 0.0) >= pos_threshold]
        if len(pos_revs) < min_pos_reviews:
            continue

        # Selección determinística de la reseña test usando semilla fija por usuario
        rng = random.Random(seed + idx)
        sorted_pos = sorted(pos_revs, key=lambda r: (r.id, r.movie_id))
        test_review = rng.choice(sorted_pos)
        train_reviews = [r for r in u_revs if r.id != test_review.id]

        eval_users.append((uid, u_revs, test_review, train_reviews))

    n_eval = len(eval_users)
    if n_eval == 0:
        empty_res = {"hit_rate": 0.0, "ndcg": 0.0}
        return {"content": empty_res, "popularity": empty_res, "random": empty_res}, 0

    hits_content: list[float] = []
    ndcg_content: list[float] = []
    hits_pop: list[float] = []
    ndcg_pop: list[float] = []
    hits_rnd: list[float] = []
    ndcg_rnd: list[float] = []

    # 3. Evaluación por lotes para el modelo de Contenido (A+)
    batch_size = 500
    for b_start in range(0, n_eval, batch_size):
        b_end = min(b_start + batch_size, n_eval)
        batch_slice = eval_users[b_start:b_end]

        profile_rows: list[csr_matrix] = []
        active_indices: list[int] = []

        for rel_idx, (_, _, _, train_revs) in enumerate(batch_slice):
            ratings = [float(r.rating or 0.0) for r in train_revs]
            mean_r = sum(ratings) / len(ratings) if ratings else 0.0

            weighted = [
                (r.movie_id, float(r.rating or 0.0) - mean_r)
                for r in train_revs
                if (float(r.rating or 0.0) - mean_r) > 0.0
            ]
            if not weighted:
                weighted = [
                    (r.movie_id, 1.0)
                    for r in train_revs
                    if float(r.rating or 0.0) >= 3.0
                ]

            p_vec = csr_matrix((1, matrix.shape[1]), dtype=np.float32)
            for mid, w in weighted:
                m_idx = movie_id_to_idx[mid]
                p_vec = p_vec + (matrix[m_idx] * w)

            if p_vec.nnz > 0:
                p_vec = normalize(p_vec, norm="l2", copy=False)
                profile_rows.append(p_vec)
                active_indices.append(rel_idx)

        batch_sim = None
        if profile_rows:
            batch_mat = vstack(profile_rows, format="csr")
            batch_sim = batch_mat.dot(matrix_t).toarray()

        active_ptr = 0
        for rel_idx, (uid, _, test_rev, train_revs) in enumerate(batch_slice):
            train_seen_ids = set(r.movie_id for r in train_revs)
            target_id = test_rev.movie_id
            user_seed = seed + b_start + rel_idx
            user_rng = random.Random(user_seed)

            # --- A. Modelo de Contenido ---
            rank_content: int | None = None
            if rel_idx in active_indices and batch_sim is not None:
                sim_row = batch_sim[active_ptr].copy()
                active_ptr += 1

                for seen_id in train_seen_ids:
                    s_idx = movie_id_to_idx.get(seen_id)
                    if s_idx is not None:
                        sim_row[s_idx] = -1.0

                take_k = min(k, max(0, n_movies - len(train_seen_ids)))
                if take_k > 0:
                    cand = np.argpartition(sim_row, -take_k)[-take_k:]
                    cand = cand[sim_row[cand] > 0.0]
                    cand = cand[np.argsort(-sim_row[cand])]
                    top_content_ids = [idx_to_movie_id[c] for c in cand[:k]]
                    if target_id in top_content_ids:
                        rank_content = top_content_ids.index(target_id) + 1

            hits_content.append(compute_hit_rate(rank_content, k=k))
            ndcg_content.append(compute_ndcg(rank_content, k=k))

            # --- B. Baseline Popularidad ---
            rank_pop: int | None = None
            pop_pairs = popularity_index.get_top_popular(limit=k, exclude_ids=train_seen_ids)
            top_pop_ids = [mid for mid, _ in pop_pairs]
            if target_id in top_pop_ids:
                rank_pop = top_pop_ids.index(target_id) + 1

            hits_pop.append(compute_hit_rate(rank_pop, k=k))
            ndcg_pop.append(compute_ndcg(rank_pop, k=k))

            # --- C. Baseline Aleatorio ---
            rank_rnd: int | None = None
            unseen = [mid for mid in all_movie_ids if mid not in train_seen_ids]
            if len(unseen) >= k:
                sampled = user_rng.sample(unseen, k)
                if target_id in sampled:
                    rank_rnd = sampled.index(target_id) + 1

            hits_rnd.append(compute_hit_rate(rank_rnd, k=k))
            ndcg_rnd.append(compute_ndcg(rank_rnd, k=k))

    results: dict[str, dict[str, float]] = {
        "content": {
            "hit_rate": float(np.mean(hits_content)),
            "ndcg": float(np.mean(ndcg_content)),
        },
        "popularity": {
            "hit_rate": float(np.mean(hits_pop)),
            "ndcg": float(np.mean(ndcg_pop)),
        },
        "random": {
            "hit_rate": float(np.mean(hits_rnd)),
            "ndcg": float(np.mean(ndcg_rnd)),
        },
    }
    return results, n_eval


def format_markdown_table(
    results: dict[str, dict[str, float]],
    n_users: int,
    k: int = DEFAULT_K,
) -> str:
    """Genera la tabla comparativa en formato Markdown requerida por el enunciado."""
    lines = [
        f"### Resultados de Evaluación Offline (Protocolo Leave-One-Out @ {k})",
        f"**Usuarios evaluados**: {n_users}",
        "",
        f"| Modelo / Estrategia | HitRate@{k} | NDCG@{k} | Ventaja sobre Popularidad |",
        "| :--- | :---: | :---: | :---: |",
    ]

    c_hr = results["content"]["hit_rate"]
    c_ndcg = results["content"]["ndcg"]
    p_hr = results["popularity"]["hit_rate"]
    p_ndcg = results["popularity"]["ndcg"]
    r_hr = results["random"]["hit_rate"]
    r_ndcg = results["random"]["ndcg"]

    diff_hr = ((c_hr - p_hr) / p_hr * 100) if p_hr > 0 else 0.0
    diff_str = f"+{diff_hr:.1f}%" if diff_hr >= 0 else f"{diff_hr:.1f}%"

    row_content = (
        f"| **Filtrado por Contenido (A+)** | **{c_hr:.4f}** | "
        f"**{c_ndcg:.4f}** | **{diff_str}** |"
    )
    lines.append(row_content)
    lines.append(f"| Popularidad Bayesiana (Baseline) | {p_hr:.4f} | {p_ndcg:.4f} | Baseline |")
    lines.append(f"| Selección Aleatoria (Baseline) | {r_hr:.4f} | {r_ndcg:.4f} | - |")
    lines.append("")
    return "\n".join(lines)


def run_evaluation() -> None:
    """Punto de entrada de evaluación ejecutable desde CLI o contenedor."""
    t0 = time.perf_counter()
    loader = DataLoader()
    movies, reviews = loader.load_all()

    results, n_users = evaluate_offline(movies, reviews)
    table = format_markdown_table(results, n_users)
    elapsed = time.perf_counter() - t0

    print(table)
    print(f"Evaluación completada exitosamente en {elapsed:.2f}s.")


if __name__ == "__main__":
    run_evaluation()
