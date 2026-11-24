"""Módulo de abstracción y fusión de fuentes de recomendación por Reciprocal Rank Fusion (RRF).

Implementa la decisión N6:
- Fusión de rangos con constante fija k=60 (Cormack et al., 2009).
- Rangos computados sobre todas las películas no vistas de cada usuario.
- Desempate determinístico y estable por puntuación descendente y movie_id ascendente.
- Soporte para fuentes heterogéneas (contenido, popularidad, SVD futuro).
- Garantía matemática: con una sola fuente activa, preserva exactamente el orden original.
"""

from typing import Any

import numpy as np

DEFAULT_RRF_K = 60
DEFAULT_W_CONTENT = 1.0
DEFAULT_W_POPULARITY = 0.0  # Determinado empíricamente por evaluación N5 (Commit 4)
DEFAULT_W_SVD = 0.0  # Determinado empíricamente por búsqueda en grilla N5 (Commit 7)


def compute_rrf_single_user(
    unseen_movie_ids: list[str],
    scores_by_source: dict[str, np.ndarray],
    weights: dict[str, float],
    k: int = DEFAULT_RRF_K,
    return_dominant_source: bool = False,
) -> Any:
    """Calcula la fusión RRF determinística sobre las películas no vistas de un usuario.

    Args:
        unseen_movie_ids: Lista de identificadores de películas no vistas ordenados por catálogo.
        scores_by_source: Diccionario {fuente: array_1d_de_scores} de longitud igual
            a unseen_movie_ids.
        weights: Diccionario {fuente: peso_w}.
        k: Constante de amortiguación (default: 60).
        return_dominant_source: Si es True, retorna tuplas (movie_id, rrf_score, dominant_source).
            Si es False, retorna tuplas (movie_id, rrf_score).

    Returns:
        Lista ordenada en orden descendente de score, desempatando por movie_id ascendente.
    """
    n_items = len(unseen_movie_ids)
    if n_items == 0:
        return []

    # Filtrar fuentes activas (con peso > 0 y scores provistos)
    active_sources = [
        src
        for src, w in weights.items()
        if w > 0.0 and src in scores_by_source and len(scores_by_source[src]) == n_items
    ]

    # Si no hay fuentes con peso > 0, usar la primera disponible o retornar lista vacía
    if not active_sources:
        if not scores_by_source:
            if return_dominant_source:
                return [(mid, 0.0, "content") for mid in sorted(unseen_movie_ids)]
            return [(mid, 0.0) for mid in sorted(unseen_movie_ids)]
        # Si todos los pesos son 0, retornar orden determinístico con score 0
        order = np.lexsort((unseen_movie_ids, np.zeros(n_items, dtype=np.float32)))
        if return_dominant_source:
            return [(unseen_movie_ids[idx], 0.0, "content") for idx in order]
        return [(unseen_movie_ids[idx], 0.0) for idx in order]

    total_rrf_scores = np.zeros(n_items, dtype=np.float64)
    contrib_by_source: dict[str, np.ndarray] = {
        src: np.zeros(n_items, dtype=np.float64) for src in active_sources
    }

    # Orden natural de IDs para desempate estable
    for src in active_sources:
        w = float(weights[src])
        scores = scores_by_source[src]

        # Soporte para ítems no rankeados (NaN): contribuyen 0 a la fuente
        valid_mask = ~np.isnan(scores)
        n_valid = int(np.sum(valid_mask))
        if n_valid == 0:
            continue

        valid_indices = np.where(valid_mask)[0]
        valid_scores = scores[valid_indices]
        valid_ids = [unseen_movie_ids[idx] for idx in valid_indices]

        # Desempate determinístico: -score primario, movie_id ascendente secundario
        sort_order = np.lexsort((valid_ids, -valid_scores))

        ranks = np.empty(n_valid, dtype=np.int32)
        # ranks 1-indexed: 1, 2, ..., n_valid
        ranks[sort_order] = np.arange(1, n_valid + 1, dtype=np.int32)

        # RRF formula: w / (k + rank)
        source_rrf = w / (float(k) + ranks)
        total_rrf_scores[valid_indices] += source_rrf
        contrib_by_source[src][valid_indices] = source_rrf

    # Orden final por RRF descendente, desempatando por movie_id
    final_order = np.lexsort((unseen_movie_ids, -total_rrf_scores))

    if not return_dominant_source:
        return [(unseen_movie_ids[idx], float(total_rrf_scores[idx])) for idx in final_order]

    # Identificar la fuente con mayor contribución efectiva por película
    result_with_sources: list[tuple[str, float, str]] = []
    for idx in final_order:
        mid = unseen_movie_ids[idx]
        score = float(total_rrf_scores[idx])
        best_src = active_sources[0]
        best_contrib = -1.0
        for src in active_sources:
            c = float(contrib_by_source[src][idx])
            if c > best_contrib:
                best_contrib = c
                best_src = src
        result_with_sources.append((mid, score, best_src))

    return result_with_sources
