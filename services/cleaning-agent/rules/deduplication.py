"""Reglas de deduplicación de películas e integridad de catálogo."""

import re
from collections import defaultdict
from typing import Any

from flix_common.contracts.audit import AnomalyType, AuditEntry

from rules.audit_builder import build_audit_entry
from rules.movies import normalize_title, normalize_year


def normalize_plot(raw_plot: Any) -> str:
    """Normaliza el texto de una sinopsis para comparar entre películas."""
    if not raw_plot or not isinstance(raw_plot, str):
        return ""
    return re.sub(r"\s+", " ", raw_plot).strip().lower()


def _movie_score(movie: dict[str, Any]) -> tuple[int, int, float, str]:
    """Calcula un puntaje determinístico de calidad de datos para elegir la película canónica.

    Criterios:
    1. Presencia de sinopsis detallada (plot / fullplot).
    2. Presencia de poster / género.
    3. Rating / votos de IMDb si están disponibles.
    4. _id como desempate estable.
    """
    has_plot = 1 if bool(movie.get("plot") or movie.get("fullplot")) else 0
    has_meta = 1 if bool(movie.get("poster") and movie.get("genres")) else 0

    imdb = movie.get("imdb")
    votes = 0
    rating = 0.0
    if isinstance(imdb, dict):
        try:
            votes = int(imdb.get("votes") or 0)
            rating = float(imdb.get("rating") or 0.0)
        except (ValueError, TypeError):
            pass
    elif isinstance(imdb, (int, float)):
        rating = float(imdb)

    # Invertir ID o usar str para desempate determinista
    doc_id = str(movie.get("_id") or movie.get("id") or "")
    return (has_plot, has_meta, rating + (votes * 0.00001), doc_id)


def deduplicate_movies(
    movies: list[dict[str, Any]],
    run_id: str | None = None,
) -> tuple[dict[str, str], list[str], list[AuditEntry]]:
    """Identifica películas duplicadas agrupando por (título_normalizado_minúsculas, año).

    Aplica clustering por sinopsis para evitar falsos positivos cuando existen
    distintas películas estrenadas el mismo año con idéntico título (FIX-L4).
    Películas sin año válido no se deduplican.

    Devuelve:
    - canonical_id_map: mapeo {id_duplicado: id_canonico} para reapuntar reseñas.
    - duplicate_ids_to_delete: lista de IDs de películas redundantes a eliminar.
    - audit_entries: lista de registros de auditoría DUPLICATE_MOVIE generados.
    """
    groups: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)

    for m in movies:
        raw_title = m.get("title")
        clean_title, _ = normalize_title(raw_title)
        raw_year = m.get("year")
        clean_year, _ = normalize_year(raw_year)

        if not clean_title or clean_year is None:
            continue

        key = (clean_title.lower(), clean_year)
        groups[key].append(m)

    canonical_id_map: dict[str, str] = {}
    duplicate_ids: list[str] = []
    audits: list[AuditEntry] = []

    for (norm_title, year), group in groups.items():
        if len(group) <= 1:
            continue

        # Clustering por sinopsis dentro del mismo grupo (título, año)
        plot_clusters: dict[str, list[dict[str, Any]]] = defaultdict(list)
        empty_plot_movies: list[dict[str, Any]] = []

        for m in group:
            p = normalize_plot(m.get("plot") or m.get("fullplot"))
            if p:
                plot_clusters[p].append(m)
            else:
                empty_plot_movies.append(m)

        clusters: list[list[dict[str, Any]]] = []
        if len(plot_clusters) == 0:
            clusters.append(empty_plot_movies)
        elif len(plot_clusters) == 1:
            single_cluster = next(iter(plot_clusters.values()))
            single_cluster.extend(empty_plot_movies)
            clusters.append(single_cluster)
        else:
            for c in plot_clusters.values():
                clusters.append(c)
            for em in empty_plot_movies:
                clusters.append([em])

        for cluster in clusters:
            if len(cluster) <= 1:
                continue

            # Ordenar por puntaje de completitud descendente para seleccionar la canónica
            sorted_cluster = sorted(cluster, key=_movie_score, reverse=True)
            canonical = sorted_cluster[0]
            canonical_id = str(canonical.get("_id") or canonical.get("id"))

            for dup in sorted_cluster[1:]:
                dup_id = str(dup.get("_id") or dup.get("id"))
                canonical_id_map[dup_id] = canonical_id
                duplicate_ids.append(dup_id)

                audits.append(
                    build_audit_entry(
                        entity_type="movie",
                        entity_id=dup_id,
                        anomaly_type=AnomalyType.DUPLICATE_MOVIE,
                        description=(
                            f"Película duplicada '{norm_title}' ({year}); "
                            f"fusionada y reasignada a canónica {canonical_id}"
                        ),
                        before={
                            "title": dup.get("title"),
                            "year": dup.get("year"),
                            "id": dup_id,
                        },
                        after={"canonical_id": canonical_id},
                        run_id=run_id,
                    )
                )

    return canonical_id_map, duplicate_ids, audits
