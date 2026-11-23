import time
from typing import Any

import numpy as np
from content_index import ContentIndex
from flix_common.logger import setup_logger

logger = setup_logger("recommender-service.neighbors")

DEFAULT_TOP_K_SIMILAR = 30
DEFAULT_BATCH_SIZE = 500


class NeighborsIndex:
    """Índice de vecinos más similares precomputados por película (top-K).

    Calcula la similitud coseno por bloques de filas contra la matriz dispersa
    normalizada L2 del ContentIndex, excluyendo la propia película y almacenando
    únicamente identificadores y puntuaciones en matrices numpy compactas.
    """

    def __init__(
        self,
        content_index: ContentIndex,
        top_k: int = DEFAULT_TOP_K_SIMILAR,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> None:
        self.content_index = content_index
        self.top_k = top_k
        self.batch_size = batch_size

        self.movie_id_to_idx = content_index.movie_id_to_idx
        self.idx_to_movie_id = content_index.idx_to_movie_id
        n_movies = len(self.idx_to_movie_id)

        # Arrays compactos para almacenar los vecinos precomputados
        self.top_indices = np.full((n_movies, self.top_k), -1, dtype=np.int32)
        self.top_scores = np.zeros((n_movies, self.top_k), dtype=np.float32)
        self.neighbor_counts = np.zeros(n_movies, dtype=np.int32)
        self.build_duration_s: float = 0.0

        if n_movies > 1 and content_index.matrix is not None:
            self._compute_neighbors()

    def _compute_neighbors(self) -> None:
        start_t = time.perf_counter()
        matrix = self.content_index.matrix
        if matrix is None:
            return

        n_movies = matrix.shape[0]
        matrix_t = matrix.T.tocsc()
        actual_k = min(self.top_k, max(0, n_movies - 1))

        if actual_k == 0:
            return

        for start_idx in range(0, n_movies, self.batch_size):
            end_idx = min(start_idx + self.batch_size, n_movies)
            block = matrix[start_idx:end_idx]

            # Producto punto disperso: bloque contra todo el catálogo (B x N)
            block_sim = block.dot(matrix_t).toarray()

            for i in range(end_idx - start_idx):
                global_idx = start_idx + i
                row = block_sim[i]

                # Excluir la propia película
                row[global_idx] = -1.0

                # Selección eficiente de los mejores candidatos sin ordenar todo el vector
                if n_movies - 1 > actual_k:
                    candidate_indices = np.argpartition(row, -actual_k)[-actual_k:]
                else:
                    candidate_indices = np.arange(n_movies)
                    candidate_indices = candidate_indices[candidate_indices != global_idx]

                candidate_scores = row[candidate_indices]
                valid_mask = candidate_scores > 0.0

                if not np.any(valid_mask):
                    continue

                valid_indices = candidate_indices[valid_mask]
                valid_scores = candidate_scores[valid_mask]

                # Ordenamiento estable: orden descendente por score, desempate por índice menor
                sort_order = np.lexsort((valid_indices, -valid_scores))
                sorted_indices = valid_indices[sort_order]
                sorted_scores = valid_scores[sort_order]

                count = min(len(sorted_indices), actual_k)
                self.top_indices[global_idx, :count] = sorted_indices[:count]
                self.top_scores[global_idx, :count] = sorted_scores[:count]
                self.neighbor_counts[global_idx] = count

        self.build_duration_s = time.perf_counter() - start_t
        total_pairs = int(np.sum(self.neighbor_counts))
        logger.info(
            f"Vecinos precomputados (top-{self.top_k}) construidos en "
            f"{self.build_duration_s:.3f}s para {n_movies} películas "
            f"({total_pairs} pares calculados)."
        )

    def get_similar_ids(
        self,
        movie_id: str,
        limit: int = 10,
    ) -> list[tuple[str, float]]:
        """Devuelve los vecinos más similares de una película como pares (movie_id, score)."""
        idx = self.movie_id_to_idx.get(movie_id)
        if idx is None:
            return []

        count = self.neighbor_counts[idx]
        if count == 0:
            return []

        take = min(max(0, limit), count)
        result: list[tuple[str, float]] = []
        for j in range(take):
            neighbor_idx = int(self.top_indices[idx, j])
            score = float(self.top_scores[idx, j])
            neighbor_id = self.idx_to_movie_id[neighbor_idx]
            result.append((neighbor_id, score))

        return result

    def get_similar_movies(
        self,
        movie_id: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Devuelve los vecinos más similares enriquecidos con la metadata y motivo."""
        source_movie = self.content_index.get_movie(movie_id)
        if source_movie is None:
            return []

        pairs = self.get_similar_ids(movie_id, limit=limit)
        results: list[dict[str, Any]] = []
        for n_id, score in pairs:
            neighbor_movie = self.content_index.get_movie(n_id)
            if neighbor_movie is not None:
                shared_genres = sorted(
                    list(set(source_movie.genres) & set(neighbor_movie.genres))
                )
                shared_directors = sorted(
                    list(set(source_movie.directors) & set(neighbor_movie.directors))
                )
                shared_cast = sorted(
                    list(set(source_movie.cast) & set(neighbor_movie.cast))
                )
                results.append({
                    "movie": neighbor_movie,
                    "score": score,
                    "strategy": "content",
                    "reason": {
                        "strategy": "content",
                        "source_movie_id": source_movie.id,
                        "source_movie_title": source_movie.title,
                        "shared_genres": shared_genres,
                        "shared_directors": shared_directors,
                        "shared_cast": shared_cast,
                    },
                })
        return results
