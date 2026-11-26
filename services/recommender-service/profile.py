"""Construcción compartida de perfiles de usuario (producción y evaluación)."""

from collections.abc import Sequence

import numpy as np
from domain import Review
from scipy.sparse import csr_matrix
from sklearn.preprocessing import normalize

IMPUTED_REVIEW_CONFIDENCE = 0.5


def compute_weighted_history(
    reviews: Sequence[Review],
    movie_id_to_idx: dict[str, int] | None = None,
    imputed_confidence: float = IMPUTED_REVIEW_CONFIDENCE,
) -> list[tuple[str, float]]:
    """Calcula pesos centrados por media personal y atenuación de reseñas imputadas (N2)."""
    valid = [
        r
        for r in reviews
        if r.rating is not None
        and (movie_id_to_idx is None or r.movie_id in movie_id_to_idx)
    ]
    if not valid:
        return []

    ratings = [float(r.rating) for r in valid if r.rating is not None]
    mean_rating = sum(ratings) / len(ratings)

    weighted: list[tuple[str, float]] = []
    for r in valid:
        diff = float(r.rating or 0.0) - mean_rating
        if diff > 0.0:
            conf = imputed_confidence if r.is_imputed else 1.0
            weighted.append((r.movie_id, diff * conf))

    if not weighted:
        for r in valid:
            if float(r.rating or 0.0) >= 3.0:
                conf = imputed_confidence if r.is_imputed else 1.0
                weighted.append((r.movie_id, 1.0 * conf))

    return weighted


def build_user_profile_vector(
    weighted: Sequence[tuple[str, float]],
    matrix: csr_matrix,
    movie_id_to_idx: dict[str, int],
) -> csr_matrix | None:
    """Construye y normaliza L2 el vector TF-IDF del perfil a partir de pesos por película."""
    if not weighted:
        return None

    profile_vec = csr_matrix((1, matrix.shape[1]), dtype=np.float32)
    for movie_id, weight in weighted:
        m_idx = movie_id_to_idx.get(movie_id)
        if m_idx is not None:
            profile_vec = profile_vec + (matrix[m_idx] * weight)

    if profile_vec.nnz == 0:
        return None

    return normalize(profile_vec, norm="l2", copy=False)


def build_user_profile_from_reviews(
    reviews: Sequence[Review],
    matrix: csr_matrix,
    movie_id_to_idx: dict[str, int],
    imputed_confidence: float = IMPUTED_REVIEW_CONFIDENCE,
) -> tuple[list[tuple[str, float]], csr_matrix | None]:
    """Calcula pesos y vector L2 del perfil de usuario en un paso compartido."""
    weighted = compute_weighted_history(
        reviews,
        movie_id_to_idx=movie_id_to_idx,
        imputed_confidence=imputed_confidence,
    )
    profile_vec = build_user_profile_vector(weighted, matrix, movie_id_to_idx)
    return weighted, profile_vec
