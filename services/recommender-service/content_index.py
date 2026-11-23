import re
import time

import numpy as np
from domain import Movie
from flix_common.logger import setup_logger
from scipy.sparse import csr_matrix, hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

logger = setup_logger("recommender-service.content_index")

DEFAULT_WEIGHTS: dict[str, float] = {
    "genres": 2.5,
    "directors": 1.5,
    "cast": 1.0,
    "plot": 1.0,
}


def _clean_token(name: str) -> str:
    """Convierte un nombre propio a un identificador unificado en minúsculas."""
    cleaned = re.sub(r"[^\w\s-]", "", name).strip().lower()
    return re.sub(r"[\s-]+", "_", cleaned)


def _prepare_genres_text(movie: Movie) -> str:
    if not movie.genres:
        return ""
    return " ".join(g.strip().lower() for g in movie.genres if g.strip())


def _prepare_directors_text(movie: Movie) -> str:
    if not movie.directors:
        return ""
    return " ".join(_clean_token(d) for d in movie.directors if d.strip())


def _prepare_cast_text(movie: Movie) -> str:
    if not movie.cast:
        return ""
    return " ".join(_clean_token(c) for c in movie.cast if c.strip())


def _prepare_plot_text(movie: Movie) -> str:
    parts = []
    if movie.plot and movie.plot.strip():
        parts.append(movie.plot.strip())
    if movie.fullplot and movie.fullplot.strip():
        parts.append(movie.fullplot.strip())
    return " ".join(parts)


class ContentIndex:
    """Índice de contenido TF-IDF por bloques de metadata con pesos y normalización L2."""

    def __init__(
        self,
        movies: list[Movie],
        weights: dict[str, float] | None = None,
    ) -> None:
        self.weights = weights or DEFAULT_WEIGHTS.copy()
        self.movies = movies
        self.movie_id_to_idx: dict[str, int] = {}
        self.idx_to_movie_id: dict[int, str] = {}
        self.movies_by_id: dict[str, Movie] = {}

        for idx, movie in enumerate(movies):
            self.movie_id_to_idx[movie.id] = idx
            self.idx_to_movie_id[idx] = movie.id
            self.movies_by_id[movie.id] = movie

        self.matrix: csr_matrix | None = None
        self.vocab_size: int = 0
        self.build_duration_s: float = 0.0

        if movies:
            self._build_index()

    def _build_index(self) -> None:
        start_t = time.perf_counter()
        n_movies = len(self.movies)

        genres_corpus = [_prepare_genres_text(m) for m in self.movies]
        directors_corpus = [_prepare_directors_text(m) for m in self.movies]
        cast_corpus = [_prepare_cast_text(m) for m in self.movies]
        plot_corpus = [_prepare_plot_text(m) for m in self.movies]

        min_df_plot = 2 if n_movies >= 10 else 1

        vec_genres = TfidfVectorizer(token_pattern=r"(?u)\b[\w-]+\b", lowercase=True)
        vec_directors = TfidfVectorizer(token_pattern=r"(?u)\b[\w_]+\b", lowercase=True)
        vec_cast = TfidfVectorizer(
            token_pattern=r"(?u)\b[\w_]+\b",
            lowercase=True,
            max_features=10000,
        )
        vec_plot = TfidfVectorizer(
            stop_words="english",
            max_features=15000,
            min_df=min_df_plot,
        )

        def safe_fit_transform(vec: TfidfVectorizer, corpus: list[str]) -> csr_matrix:
            if not any(text.strip() for text in corpus):
                return csr_matrix((n_movies, 0), dtype=np.float32)
            return vec.fit_transform(corpus).astype(np.float32)

        mat_genres = safe_fit_transform(vec_genres, genres_corpus)
        mat_directors = safe_fit_transform(vec_directors, directors_corpus)
        mat_cast = safe_fit_transform(vec_cast, cast_corpus)
        mat_plot = safe_fit_transform(vec_plot, plot_corpus)

        w_genres = float(self.weights.get("genres", 1.0))
        w_directors = float(self.weights.get("directors", 1.0))
        w_cast = float(self.weights.get("cast", 1.0))
        w_plot = float(self.weights.get("plot", 1.0))

        scaled_blocks = []
        if mat_genres.shape[1] > 0:
            scaled_blocks.append(mat_genres.multiply(w_genres))
        if mat_directors.shape[1] > 0:
            scaled_blocks.append(mat_directors.multiply(w_directors))
        if mat_cast.shape[1] > 0:
            scaled_blocks.append(mat_cast.multiply(w_cast))
        if mat_plot.shape[1] > 0:
            scaled_blocks.append(mat_plot.multiply(w_plot))

        if scaled_blocks:
            combined = hstack(scaled_blocks, format="csr")
            self.matrix = normalize(combined, norm="l2", copy=False)
        else:
            self.matrix = csr_matrix((n_movies, 0), dtype=np.float32)

        self.vocab_size = (
            len(getattr(vec_genres, "vocabulary_", {}))
            + len(getattr(vec_directors, "vocabulary_", {}))
            + len(getattr(vec_cast, "vocabulary_", {}))
            + len(getattr(vec_plot, "vocabulary_", {}))
        )
        self.build_duration_s = time.perf_counter() - start_t

        logger.info(
            f"Índice de contenido TF-IDF construido en {self.build_duration_s:.3f}s: "
            f"{n_movies} películas, matriz {self.matrix.shape}, "
            f"vocabulario total={self.vocab_size} términos."
        )

    def get_vector(self, movie_id: str) -> csr_matrix | None:
        idx = self.movie_id_to_idx.get(movie_id)
        if idx is None or self.matrix is None:
            return None
        return self.matrix[idx]

    def get_movie(self, movie_id: str) -> Movie | None:
        return self.movies_by_id.get(movie_id)
