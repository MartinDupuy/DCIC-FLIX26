import time
from typing import Any

import numpy as np
from domain import Movie
from flix_common.logger import setup_logger

logger = setup_logger("recommender-service.popularity")

DEFAULT_TOP_N_POPULAR = 50


def clean_rating(rating: float | int | str | None) -> float | None:
    """Normaliza y sanea el rating numérico asegurando rango [0.0, 10.0]."""
    if rating is None:
        return None
    try:
        val = float(rating)
        if 10.0 < val <= 100.0:
            val = val / 10.0
        elif val < 0.0 or val > 100.0:
            return None
        return round(val, 2)
    except (ValueError, TypeError):
        return None


def clean_votes(votes: int | str | None) -> int:
    """Normaliza y sanea la cantidad de votos asegurando un entero no negativo."""
    if votes is None:
        return 0
    try:
        if isinstance(votes, str):
            votes = votes.replace(",", "").strip()
        val = int(votes)
        return max(0, val)
    except (ValueError, TypeError):
        return 0


class PopularityIndex:
    """Índice global de popularidad bayesiana estilo IMDb para cold start.

    Fórmula: WR = (v / (v + m)) * R + (m / (v + m)) * C
    Donde:
        R: Rating promedio de la película.
        v: Cantidad de votos de la película.
        m: Umbral de votos mínimos (percentil de votos o configurado).
        C: Media global de ratings en el catálogo.
    """

    def __init__(
        self,
        movies: list[Movie],
        min_votes: float | None = None,
        default_top_n: int = DEFAULT_TOP_N_POPULAR,
    ) -> None:
        self.movies = movies
        self.movies_by_id: dict[str, Movie] = {m.id: m for m in movies}
        self.default_top_n = default_top_n

        self.c: float = 0.0
        self.m: float = 0.0
        self.scores: dict[str, float] = {}
        self.ranked_movie_ids: list[str] = []
        self.build_duration_s: float = 0.0

        if movies:
            self._build_index(min_votes)

    def _build_index(self, min_votes_param: float | None) -> None:
        start_t = time.perf_counter()

        valid_ratings: list[float] = []
        valid_votes: list[int] = []

        for m in self.movies:
            r = clean_rating(m.imdb_rating)
            v = clean_votes(m.imdb_votes)
            if r is not None:
                valid_ratings.append(r)
            if v > 0:
                valid_votes.append(v)

        # 1. Media global del catálogo C
        self.c = float(np.mean(valid_ratings)) if valid_ratings else 0.0

        # 2. Umbral de votos m
        if min_votes_param is not None:
            self.m = max(1.0, float(min_votes_param))
        elif valid_votes:
            # Percentil 75 de votos entre películas con votos
            p75 = float(np.percentile(valid_votes, 75))
            self.m = max(1.0, p75)
        else:
            self.m = 10.0

        # 3. Cálculo de Weighted Rating para cada película
        scored_items: list[tuple[str, float, int]] = []
        for m in self.movies:
            r = clean_rating(m.imdb_rating)
            v = clean_votes(m.imdb_votes)

            # Película sin rating se asume en la media C
            eff_r = r if r is not None else self.c

            if v + self.m > 0:
                wr = (v / (v + self.m)) * eff_r + (self.m / (v + self.m)) * self.c
            else:
                wr = self.c

            self.scores[m.id] = float(wr)
            scored_items.append((m.id, wr, v))

        # 4. Ordenamiento estable:
        # Mayor WR descendente, desempate por votos descendentes, luego id menor
        scored_items.sort(key=lambda item: (-item[1], -item[2], item[0]))
        self.ranked_movie_ids = [item[0] for item in scored_items]

        self.build_duration_s = time.perf_counter() - start_t
        top_titles = [
            self.movies_by_id[mid].title
            for mid in self.ranked_movie_ids[:3]
            if mid in self.movies_by_id
        ]
        logger.info(
            f"Índice de popularidad bayesiana construido en {self.build_duration_s:.3f}s: "
            f"{len(self.movies)} películas, C={self.c:.2f}, m={self.m:.1f}. "
            f"Top 3: {top_titles}."
        )

    def get_score(self, movie_id: str) -> float:
        """Devuelve el score bayesiano de una película o 0.0 si no existe."""
        return self.scores.get(movie_id, 0.0)

    def get_top_popular(
        self,
        limit: int = DEFAULT_TOP_N_POPULAR,
        exclude_ids: set[str] | None = None,
    ) -> list[tuple[str, float]]:
        """Devuelve los IDs y scores de las películas más populares excluyendo vistas."""
        excluded = exclude_ids or set()
        result: list[tuple[str, float]] = []

        for mid in self.ranked_movie_ids:
            if mid in excluded:
                continue
            result.append((mid, self.scores[mid]))
            if len(result) >= limit:
                break

        return result

    def get_top_popular_movies(
        self,
        limit: int = DEFAULT_TOP_N_POPULAR,
        exclude_ids: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Devuelve las películas más populares enriquecidas con su objeto de dominio."""
        pairs = self.get_top_popular(limit=limit, exclude_ids=exclude_ids)
        result: list[dict[str, Any]] = []

        for mid, score in pairs:
            movie = self.movies_by_id.get(mid)
            if movie is not None:
                result.append({
                    "movie": movie,
                    "score": score,
                    "strategy": "popular",
                })

        return result
