import time
from dataclasses import dataclass, field
from profile import build_user_profile_from_reviews
from typing import Any

import numpy as np
from content_index import ContentIndex
from domain import Movie, Review
from flix_common.logger import setup_logger
from fusion import (
    DEFAULT_RRF_K,
    DEFAULT_W_CONTENT,
    DEFAULT_W_POPULARITY,
    DEFAULT_W_SVD,
    compute_rrf_single_user,
)
from popularity import PopularityIndex
from scipy.sparse import csr_matrix, vstack
from svd_model import SVDCollaborativeModel

logger = setup_logger("recommender-service.user_recommender")

DEFAULT_TOP_N_RECOMMENDATIONS = 50
DEFAULT_USER_BATCH_SIZE = 500


@dataclass(frozen=True)
class UserRecommendationItem:
    movie_id: str
    score: float
    strategy: str  # "content" | "popular"
    source_movie_id: str | None = None
    source_movie_title: str | None = None
    shared_genres: list[str] = field(default_factory=list)
    shared_directors: list[str] = field(default_factory=list)
    shared_cast: list[str] = field(default_factory=list)


def _compute_shared_attributes(
    source_movie: Movie,
    rec_movie: Movie,
) -> tuple[list[str], list[str], list[str]]:
    """Calcula los atributos compartidos entre la película origen y la recomendada."""
    genres = sorted(list(set(source_movie.genres) & set(rec_movie.genres)))
    directors = sorted(list(set(source_movie.directors) & set(rec_movie.directors)))
    cast = sorted(list(set(source_movie.cast) & set(rec_movie.cast)))
    return genres, directors, cast


def rank_content_with_popularity_fallback(
    sim_row: np.ndarray,
    seen_ids: set[str],
    movie_id_to_idx: dict[str, int],
    idx_to_movie_id: list[str],
    popularity_index: PopularityIndex | None,
    top_n: int,
) -> tuple[list[tuple[int, float]], list[tuple[str, float]]]:
    """Selecciona top-N por contenido y completa con popularidad si faltan ítems."""
    n_movies = len(idx_to_movie_id)
    scores = sim_row.copy()
    for seen_id in seen_ids:
        seen_idx = movie_id_to_idx.get(seen_id)
        if seen_idx is not None:
            scores[seen_idx] = -1.0

    valid_k = min(top_n, max(0, n_movies - len(seen_ids)))
    content_pairs: list[tuple[int, float]] = []
    if valid_k > 0:
        candidate_indices = np.argpartition(scores, -valid_k)[-valid_k:]
        candidate_scores = scores[candidate_indices]
        pos_mask = candidate_scores > 0.0
        if np.any(pos_mask):
            cand_pos_indices = candidate_indices[pos_mask]
            cand_pos_scores = candidate_scores[pos_mask]
            order = np.lexsort((cand_pos_indices, -cand_pos_scores))
            for c_idx, c_score in zip(
                cand_pos_indices[order], cand_pos_scores[order], strict=True
            ):
                content_pairs.append((int(c_idx), float(c_score)))

    pop_pairs: list[tuple[str, float]] = []
    if len(content_pairs) < top_n and popularity_index is not None:
        needed = top_n - len(content_pairs)
        already = seen_ids | {idx_to_movie_id[c_idx] for c_idx, _ in content_pairs}
        pop_pairs = popularity_index.get_top_popular(limit=needed, exclude_ids=already)

    return content_pairs, pop_pairs


class UserRecommenderIndex:
    """Índice de recomendaciones personalizadas por usuario (top-N) con explicaciones.

    Construye el perfil de cada usuario centrando sus calificaciones en su media
    personal (descartando valores <= 0), evalúa el catálogo no visto por lotes
    matriciales vectorizados y genera explicaciones estructuradas.
    Resuelve cold start de usuario con popularidad bayesiana.
    """

    def __init__(
        self,
        content_index: ContentIndex,
        popularity_index: PopularityIndex,
        reviews: list[Review],
        top_n: int = DEFAULT_TOP_N_RECOMMENDATIONS,
        batch_size: int = DEFAULT_USER_BATCH_SIZE,
        known_user_ids: set[str] | None = None,
        w_content: float = DEFAULT_W_CONTENT,
        w_popularity: float = DEFAULT_W_POPULARITY,
        svd_model: SVDCollaborativeModel | None = None,
        w_svd: float = DEFAULT_W_SVD,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> None:
        self.content_index = content_index
        self.popularity_index = popularity_index
        self.reviews = reviews
        self.top_n = top_n
        self.batch_size = batch_size
        self.known_user_ids: set[str] = (
            set(known_user_ids)
            if known_user_ids is not None
            else {r.user_id for r in reviews}
        )
        self.w_content = w_content
        self.w_popularity = w_popularity
        self.svd_model = svd_model
        self.w_svd = w_svd
        self.rrf_k = rrf_k

        self.user_recommendations: dict[str, list[UserRecommendationItem]] = {}
        self.user_count: int = 0
        self.build_duration_s: float = 0.0

        if content_index.matrix is not None and reviews:
            self._build_index()

    def is_known_user(self, user_id: str) -> bool:
        """Determina si el usuario está registrado o tiene historial en el sistema."""
        return user_id in self.known_user_ids

    def register_user(self, user_id: str) -> None:
        """Registra un usuario en el conjunto de usuarios conocidos (cold start)."""
        self.known_user_ids.add(user_id)

    def _build_index(self) -> None:
        start_t = time.perf_counter()
        matrix = self.content_index.matrix
        if matrix is None:
            return

        movie_id_to_idx = self.content_index.movie_id_to_idx
        matrix_t = matrix.T.tocsc()

        # 1. Agrupar reseñas por usuario (separando matriz de vistas totales)
        user_review_history: dict[str, list[Review]] = {}
        all_user_seen: dict[str, set[str]] = {}
        user_full_reviews: dict[str, list[Review]] = {}
        for r in self.reviews:
            all_user_seen.setdefault(r.user_id, set()).add(r.movie_id)
            user_full_reviews.setdefault(r.user_id, []).append(r)
            if r.rating is not None and r.movie_id in movie_id_to_idx:
                user_review_history.setdefault(r.user_id, []).append(r)

        unique_users = sorted(user_review_history.keys())
        self.user_count = len(unique_users)

        # 2. Procesar perfiles por lotes de usuarios
        for start_idx in range(0, self.user_count, self.batch_size):
            end_idx = min(start_idx + self.batch_size, self.user_count)
            batch_uids = unique_users[start_idx:end_idx]

            profile_rows: list[csr_matrix] = []
            active_uids: list[str] = []
            user_weighted_movies: dict[str, list[tuple[str, float]]] = {}

            for uid in batch_uids:
                weighted, profile_vec = build_user_profile_from_reviews(
                    user_review_history[uid],
                    matrix,
                    movie_id_to_idx,
                )
                if not weighted:
                    continue

                user_weighted_movies[uid] = weighted
                if profile_vec is not None:
                    profile_rows.append(profile_vec)
                    active_uids.append(uid)

            if not profile_rows:
                continue

            # Multiplicación matricial por lote (B_users x N_movies)
            batch_matrix = vstack(profile_rows, format="csr")
            batch_sim = batch_matrix.dot(matrix_t).toarray()

            for i, uid in enumerate(active_uids):
                self.user_recommendations[uid] = self._build_single_user_recs(
                    sim_row=batch_sim[i],
                    seen_ids=all_user_seen.get(uid, set()),
                    user_weighted=user_weighted_movies[uid],
                    user_reviews=user_full_reviews.get(uid, []),
                )

        self.user_count = max(self.user_count, len(self.user_recommendations))
        self.build_duration_s = time.perf_counter() - start_t
        logger.info(
            f"Recomendaciones personalizadas construidas en {self.build_duration_s:.3f}s "
            f"para {len(self.user_recommendations)} usuarios "
            f"(top-{self.top_n} por usuario con explicaciones)."
        )

    def _build_single_user_recs(
        self,
        sim_row: np.ndarray,
        seen_ids: set[str],
        user_weighted: list[tuple[str, float]],
        user_reviews: list[Review],
    ) -> list[UserRecommendationItem]:
        """Calcula el top-N de recomendaciones con explicaciones para un único usuario."""
        matrix = self.content_index.matrix
        assert matrix is not None
        movie_id_to_idx = self.content_index.movie_id_to_idx
        idx_to_movie_id = self.content_index.idx_to_movie_id
        n_movies = matrix.shape[0]

        has_svd = (
            self.w_svd > 0.0
            and self.svd_model is not None
            and self.svd_model.is_fitted
        )

        if self.w_popularity > 0.0 or has_svd:
            unseen_indices = [
                idx for idx in range(n_movies)
                if idx_to_movie_id[idx] not in seen_ids
            ]
            unseen_ids = [idx_to_movie_id[idx] for idx in unseen_indices]
            c_scores = sim_row[unseen_indices]
            p_scores = np.array(
                [self.popularity_index.scores.get(mid, 0.0) for mid in unseen_ids],
                dtype=np.float32,
            )
            scores_by_source = {"content": c_scores, "popularity": p_scores}
            weights_by_source = {
                "content": self.w_content,
                "popularity": self.w_popularity,
            }

            if has_svd and self.svd_model is not None:
                scores_by_source["svd"] = self.svd_model.score_single_user(
                    user_reviews, unseen_ids
                )
                weights_by_source["svd"] = self.w_svd

            fused_ranked = compute_rrf_single_user(
                unseen_movie_ids=unseen_ids,
                scores_by_source=scores_by_source,
                weights=weights_by_source,
                k=self.rrf_k,
                return_dominant_source=True,
            )
            top_fused = fused_ranked[: self.top_n]
            sorted_indices = np.array(
                [movie_id_to_idx[mid] for mid, _, _ in top_fused], dtype=np.int32
            )
            sorted_scores = np.array(
                [score for _, score, _ in top_fused], dtype=np.float32
            )
            sorted_sources = [dom_src for _, _, dom_src in top_fused]
        else:
            content_pairs, _ = rank_content_with_popularity_fallback(
                sim_row=sim_row,
                seen_ids=seen_ids,
                movie_id_to_idx=movie_id_to_idx,
                idx_to_movie_id=idx_to_movie_id,
                popularity_index=None,
                top_n=self.top_n,
            )
            sorted_indices = np.array(
                [c_idx for c_idx, _ in content_pairs], dtype=np.int32
            )
            sorted_scores = np.array(
                [c_score for _, c_score in content_pairs], dtype=np.float32
            )
            sorted_sources = ["content"] * len(sorted_indices)

        recs: list[UserRecommendationItem] = []
        best_source_ids: list[str | None] = []
        if len(sorted_indices) > 0 and user_weighted:
            src_indices = [movie_id_to_idx[mid] for mid, _ in user_weighted]
            src_weights = np.array([w for _, w in user_weighted], dtype=np.float32)

            rec_matrix_block = matrix[sorted_indices]
            src_matrix_block = matrix[src_indices]

            contrib_matrix = rec_matrix_block.dot(src_matrix_block.T).toarray()
            contrib_matrix = contrib_matrix * src_weights

            best_src_idx_in_user = np.argmax(contrib_matrix, axis=1)
            best_source_ids = [user_weighted[idx][0] for idx in best_src_idx_in_user]
        else:
            best_source_ids = [None] * len(sorted_indices)

        for j in range(len(sorted_indices)):
            rec_idx = int(sorted_indices[j])
            rec_id = idx_to_movie_id[rec_idx]
            rec_score = float(sorted_scores[j])
            rec_movie = self.content_index.get_movie(rec_id)
            if rec_movie is None:
                continue

            raw_src = sorted_sources[j] if j < len(sorted_sources) else "content"
            if raw_src == "svd":
                item_strategy = "collaborative"
            elif raw_src in ("popularity", "popular"):
                item_strategy = "popular"
            else:
                item_strategy = "content"

            best_source_id = None
            source_title = None
            sh_genres: list[str] = []
            sh_directors: list[str] = []
            sh_cast: list[str] = []

            if item_strategy == "content":
                best_source_id = best_source_ids[j] if j < len(best_source_ids) else None
                source_movie = (
                    self.content_index.get_movie(best_source_id)
                    if best_source_id
                    else None
                )
                source_title = source_movie.title if source_movie else None
                if source_movie:
                    sh_genres, sh_directors, sh_cast = _compute_shared_attributes(
                        source_movie, rec_movie
                    )

            recs.append(
                UserRecommendationItem(
                    movie_id=rec_id,
                    score=rec_score,
                    strategy=item_strategy,
                    source_movie_id=best_source_id,
                    source_movie_title=source_title,
                    shared_genres=sh_genres,
                    shared_directors=sh_directors,
                    shared_cast=sh_cast,
                )
            )

        if len(recs) < self.top_n:
            needed = self.top_n - len(recs)
            already_included = seen_ids.union({item.movie_id for item in recs})
            pop_fill = self.popularity_index.get_top_popular(
                limit=needed,
                exclude_ids=already_included,
            )
            for p_id, p_score in pop_fill:
                recs.append(
                    UserRecommendationItem(
                        movie_id=p_id,
                        score=p_score,
                        strategy="popular",
                    )
                )

        return recs

    def update_user_incremental(
        self,
        user_id: str,
        movie_id: str,
        rating: int,
        review_id: str | None = None,
    ) -> bool:
        """Actualiza el perfil y las recomendaciones de un único usuario sin reentrenar (F4)."""
        matrix = self.content_index.matrix
        if matrix is None:
            return False

        self.known_user_ids.add(user_id)
        updated_rev = Review(
            id=review_id or f"inc_{user_id}_{movie_id}",
            user_id=user_id,
            movie_id=movie_id,
            rating=rating,
        )

        # Upsert por (user_id, movie_id) respetando 'el último voto gana'
        new_reviews: list[Review] = []
        replaced = False
        for rev in self.reviews:
            if rev.user_id == user_id and rev.movie_id == movie_id:
                if not replaced:
                    new_reviews.append(updated_rev)
                    replaced = True
            else:
                new_reviews.append(rev)
        if not replaced:
            new_reviews.append(updated_rev)
        self.reviews = new_reviews

        user_reviews = [r for r in self.reviews if r.user_id == user_id]
        seen_ids = {r.movie_id for r in user_reviews}
        movie_id_to_idx = self.content_index.movie_id_to_idx
        rated_reviews = [
            r for r in user_reviews if r.rating is not None and r.movie_id in movie_id_to_idx
        ]

        weighted, profile_vec = build_user_profile_from_reviews(
            rated_reviews,
            matrix,
            movie_id_to_idx,
        )
        if not weighted or profile_vec is None:
            pop_fill = self.popularity_index.get_top_popular(
                limit=self.top_n,
                exclude_ids=seen_ids,
            )
            self.user_recommendations[user_id] = [
                UserRecommendationItem(movie_id=p_id, score=p_score, strategy="popular")
                for p_id, p_score in pop_fill
            ]
        else:
            sim_row = profile_vec.dot(matrix.T.tocsc()).toarray()[0]
            self.user_recommendations[user_id] = self._build_single_user_recs(
                sim_row=sim_row,
                seen_ids=seen_ids,
                user_weighted=weighted,
                user_reviews=user_reviews,
            )

        self.user_count = max(self.user_count, len(self.user_recommendations))
        return True

    def get_recommendations(
        self,
        user_id: str,
        limit: int = 10,
    ) -> list[UserRecommendationItem] | None:
        """Obtiene las recomendaciones para un usuario o fallback popular en cold start.

        Devuelve None si el usuario es desconocido (no está en known_user_ids).
        """
        if not self.is_known_user(user_id):
            return None

        if user_id in self.user_recommendations:
            return self.user_recommendations[user_id][:limit]

        # Cold start: usuario conocido sin historial positivo o sin historial
        popular_items = self.popularity_index.get_top_popular(limit=limit)
        return [
            UserRecommendationItem(
                movie_id=mid,
                score=score,
                strategy="popular",
            )
            for mid, score in popular_items
        ]

    def get_recommendations_enriched(
        self,
        user_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]] | None:
        """Devuelve las recomendaciones enriquecidas con metadata de película y explicación.

        Devuelve None si el usuario es desconocido.
        """
        items = self.get_recommendations(user_id=user_id, limit=limit)
        if items is None:
            return None

        results: list[dict[str, Any]] = []
        for item in items:
            movie = self.content_index.get_movie(item.movie_id)
            if movie is None:
                continue

            results.append({
                "movie": movie,
                "score": item.score,
                "strategy": item.strategy,
                "reason": {
                    "strategy": item.strategy,
                    "source_movie_id": item.source_movie_id,
                    "source_movie_title": item.source_movie_title,
                    "shared_genres": item.shared_genres,
                    "shared_directors": item.shared_directors,
                    "shared_cast": item.shared_cast,
                },
            })

        return results
