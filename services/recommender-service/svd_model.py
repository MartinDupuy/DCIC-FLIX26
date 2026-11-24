"""Módulo de recomendación colaborativa PureSVD mediante factorización matricial dispersa.

Implementa la decisión metodológica N7 (Etapa E5b):
- Factorización mediante scipy.sparse.linalg.svds con arranque determinístico.
- Entrenamiento exclusivo con valoraciones originales de entrenamiento (Decisión N2).
- Soporte para dos variantes: ratings centrados por media de usuario y binarizada (>= 4.0).
- Puntuación por fold-in matricial: p_u @ V_k @ V_k^T.
- Omisión de la fuente (NaN) para usuarios con fila nula o sin historial original.
- Exclusión de rango (NaN / aporte 0 a RRF) para películas sin reseñas de entrenamiento.
"""

import time
from typing import Literal

import numpy as np
from domain import Movie, Review
from flix_common.logger import setup_logger
from scipy.sparse import csr_matrix
from scipy.sparse.linalg import svds

logger = setup_logger("recommender-service.svd_model")

SVDVariant = Literal["centered", "binarized"]
DEFAULT_SVD_FACTORS = 20
DEFAULT_RANDOM_STATE = 42


class SVDCollaborativeModel:
    """Modelo colaborativo PureSVD para catálogo disperso con fold-in determinístico."""

    def __init__(
        self,
        variant: SVDVariant = "centered",
        n_factors: int = DEFAULT_SVD_FACTORS,
        random_state: int = DEFAULT_RANDOM_STATE,
        pos_threshold: float = 4.0,
    ) -> None:
        self.variant: SVDVariant = variant
        self.n_factors: int = n_factors
        self.random_state: int = random_state
        self.pos_threshold: float = pos_threshold

        self.movie_id_to_idx: dict[str, int] = {}
        self.idx_to_movie_id: dict[int, str] = {}
        self.active_movie_ids: set[str] = set()
        self.active_movie_indices: set[int] = set()

        self.V_k: np.ndarray | None = None  # shape: (n_movies, n_factors)
        self.user_means: dict[str, float] = {}
        self.is_fitted: bool = False
        self.build_duration_s: float = 0.0

    def fit(self, movies: list[Movie], train_reviews: list[Review]) -> "SVDCollaborativeModel":
        """Ajusta la descomposición PureSVD sobre las reseñas de entrenamiento."""
        start_t = time.perf_counter()
        n_movies = len(movies)
        self.movie_id_to_idx = {m.id: i for i, m in enumerate(movies)}
        self.idx_to_movie_id = {i: m.id for i, m in enumerate(movies)}

        # 1. Filtrar solo valoraciones originales en catálogo (Decisión N2: sin imputadas)
        orig_reviews = [
            r
            for r in train_reviews
            if not r.is_imputed and r.rating is not None and r.movie_id in self.movie_id_to_idx
        ]

        # 2. Registrar películas con al menos una reseña de entrenamiento
        self.active_movie_ids = {r.movie_id for r in orig_reviews}
        self.active_movie_indices = {self.movie_id_to_idx[mid] for mid in self.active_movie_ids}

        # 3. Agrupar por usuario y calcular medias sobre ratings originales
        user_ratings_map: dict[str, list[tuple[str, float]]] = {}
        for r in orig_reviews:
            user_ratings_map.setdefault(r.user_id, []).append((r.movie_id, float(r.rating or 0.0)))

        unique_users = sorted(user_ratings_map.keys())
        n_users = len(unique_users)

        for uid in unique_users:
            u_ratings = [item[1] for item in user_ratings_map[uid]]
            self.user_means[uid] = sum(u_ratings) / len(u_ratings) if u_ratings else 0.0

        # Si no hay suficientes usuarios o películas para n_factors
        effective_k = min(self.n_factors, max(1, min(n_users, len(self.active_movie_ids)) - 1))
        if effective_k < 1 or n_users < 2 or len(self.active_movie_ids) < 2:
            logger.warning("Datos insuficientes para factorización SVD. Modelo no ajustado.")
            self.is_fitted = False
            self.V_k = np.zeros((n_movies, self.n_factors), dtype=np.float32)
            return self

        # 4. Construir la matriz dispersa según la variante
        rows: list[int] = []
        cols: list[int] = []
        data: list[float] = []

        for u_idx, uid in enumerate(unique_users):
            history = user_ratings_map[uid]

            if self.variant == "centered":
                mean_r = self.user_means[uid]
                for mid, r_val in history:
                    diff = r_val - mean_r
                    if abs(diff) > 1e-6:
                        rows.append(u_idx)
                        cols.append(self.movie_id_to_idx[mid])
                        data.append(diff)
            elif self.variant == "binarized":
                for mid, r_val in history:
                    if r_val >= self.pos_threshold:
                        rows.append(u_idx)
                        cols.append(self.movie_id_to_idx[mid])
                        data.append(1.0)

        if not data:
            logger.warning("Matriz de entrenamiento SVD vacía tras transformación.")
            self.is_fitted = False
            self.V_k = np.zeros((n_movies, self.n_factors), dtype=np.float32)
            return self

        r_matrix = csr_matrix(
            (data, (rows, cols)),
            shape=(n_users, n_movies),
            dtype=np.float64,
        )

        # 5. Factorización determinística con svds
        try:
            _, _, vt = svds(
                r_matrix,
                k=effective_k,
                random_state=self.random_state,
                tol=1e-5,
            )
            # vt shape: (effective_k, n_movies) -> V_k shape: (n_movies, effective_k)
            # Si effective_k < n_factors, rellenar con ceros
            vk_computed = vt.T.astype(np.float32)
            if effective_k < self.n_factors:
                pad = np.zeros((n_movies, self.n_factors - effective_k), dtype=np.float32)
                self.V_k = np.hstack([vk_computed, pad])
            else:
                self.V_k = vk_computed
            self.is_fitted = True
        except Exception as e:
            logger.error(f"Fallo en svds: {e}. Modelo SVD inactivo.")
            self.is_fitted = False
            self.V_k = np.zeros((n_movies, self.n_factors), dtype=np.float32)

        self.build_duration_s = time.perf_counter() - start_t
        logger.info(
            f"PureSVD ({self.variant}, k={self.n_factors}) ajustado en "
            f"{self.build_duration_s:.3f}s: {n_users} usuarios, {len(self.active_movie_ids)} "
            f"películas activas, V_k={self.V_k.shape}."
        )
        return self

    def score_single_user(
        self,
        user_reviews: list[Review],
        unseen_movie_ids: list[str],
    ) -> np.ndarray:
        """Puntúa las películas no vistas de un usuario mediante fold-in determinístico.

        Devuelve un array de scores alineado con unseen_movie_ids.
        Las películas sin reseñas de entrenamiento y los usuarios con vector nulo
        reciben np.nan (omisión de la fuente según N7).
        """
        n_unseen = len(unseen_movie_ids)
        if n_unseen == 0 or not self.is_fitted or self.V_k is None:
            return np.full(n_unseen, np.nan, dtype=np.float32)

        # 1. Filtrar solo reseñas originales de este usuario (N2)
        orig = [
            r
            for r in user_reviews
            if not r.is_imputed and r.rating is not None and r.movie_id in self.movie_id_to_idx
        ]
        if not orig:
            return np.full(n_unseen, np.nan, dtype=np.float32)

        ratings = [float(r.rating or 0.0) for r in orig]

        # 2. Construir vector de usuario r_u
        if self.variant == "centered":
            mean_r = sum(ratings) / len(ratings)
            weights = [(r.movie_id, float(r.rating or 0.0) - mean_r) for r in orig]
            # Si todos los ratings son idénticos a la media o fila nula -> omitir fuente
            weights = [(mid, diff) for mid, diff in weights if abs(diff) > 1e-6]
            if not weights:
                return np.full(n_unseen, np.nan, dtype=np.float32)
        elif self.variant == "binarized":
            weights = [
                (r.movie_id, 1.0)
                for r in orig
                if float(r.rating or 0.0) >= self.pos_threshold
            ]
            if not weights:
                return np.full(n_unseen, np.nan, dtype=np.float32)
        else:
            return np.full(n_unseen, np.nan, dtype=np.float32)

        # 3. Fold-in: z_u = r_u @ V_k (shape: (n_factors,))
        # Calculado dispersamente sumando las filas de V_k ponderadas
        z_u = np.zeros(self.V_k.shape[1], dtype=np.float32)
        for mid, w in weights:
            m_idx = self.movie_id_to_idx[mid]
            z_u += self.V_k[m_idx] * np.float32(w)

        if np.all(np.abs(z_u) < 1e-8):
            return np.full(n_unseen, np.nan, dtype=np.float32)

        # 4. Multiplicación de candidatos no vistos: y_hat = z_u @ V_unseen^T
        unseen_indices = [self.movie_id_to_idx.get(mid, -1) for mid in unseen_movie_ids]
        valid_unseen_mask = np.array([idx != -1 for idx in unseen_indices], dtype=bool)

        scores = np.full(n_unseen, np.nan, dtype=np.float32)
        valid_pos = np.where(valid_unseen_mask)[0]
        actual_indices = [unseen_indices[i] for i in valid_pos]

        # V_block shape: (len(valid_pos), n_factors)
        v_block = self.V_k[actual_indices]
        pred_scores = v_block.dot(z_u)

        # Asignar scores solo a películas activas (con reseñas de entrenamiento, N7)
        for i, global_idx in enumerate(actual_indices):
            pos_in_unseen = valid_pos[i]
            if global_idx in self.active_movie_indices:
                scores[pos_in_unseen] = pred_scores[i]
            else:
                scores[pos_in_unseen] = np.nan

        return scores
