"""Reglas de deduplicación de películas e integridad de catálogo."""

import logging
import re
from collections import defaultdict
from typing import Any

from flix_common.contracts.audit import AnomalyType, AuditEntry

from rules.audit_builder import build_audit_entry
from rules.movies import normalize_title, normalize_year

logger = logging.getLogger("cleaning-agent.deduplication")


def normalize_plot(raw_plot: Any) -> str:
    """Normaliza el texto de una sinopsis para comparar entre películas."""
    if not raw_plot or not isinstance(raw_plot, str):
        return ""
    return re.sub(r"\s+", " ", raw_plot).strip().lower()


def _extract_imdb_id(movie: dict[str, Any]) -> str | None:
    """Extrae el identificador imdb.id normalizado si está presente."""
    imdb = movie.get("imdb")
    if isinstance(imdb, dict):
        raw_id = imdb.get("id")
        if raw_id is not None and str(raw_id).strip():
            return str(raw_id).strip()
    return None


def _normalize_directors(movie: dict[str, Any]) -> frozenset[str]:
    """Devuelve el conjunto normalizado de directores no vacíos."""
    raw = movie.get("directors")
    if not isinstance(raw, list):
        return frozenset()
    return frozenset(
        re.sub(r"\s+", " ", str(d)).strip().lower()
        for d in raw
        if d is not None and str(d).strip()
    )


def _has_identity_evidence(movie_a: dict[str, Any], movie_b: dict[str, Any]) -> bool:
    """Exige coincidencia de imdb.id o de directores no vacíos cuando falta sinopsis."""
    imdb_a = _extract_imdb_id(movie_a)
    imdb_b = _extract_imdb_id(movie_b)
    if imdb_a is not None and imdb_b is not None and imdb_a == imdb_b:
        return True

    dirs_a = _normalize_directors(movie_a)
    dirs_b = _normalize_directors(movie_b)
    return bool(dirs_a and dirs_b and dirs_a == dirs_b)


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
    discarded_no_evidence = 0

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
            # Sin sinopsis: agrupar solo si hay evidencia mínima (imdb.id o directores)
            sorted_empty = sorted(empty_plot_movies, key=_movie_score, reverse=True)
            unplotted_clusters: list[list[dict[str, Any]]] = []
            for em in sorted_empty:
                matched = False
                for uc in unplotted_clusters:
                    if _has_identity_evidence(uc[0], em):
                        uc.append(em)
                        matched = True
                        break
                if not matched:
                    unplotted_clusters.append([em])
            if len(unplotted_clusters) > 1:
                discarded_no_evidence += len(unplotted_clusters) - 1
            clusters.extend(unplotted_clusters)
        elif len(plot_clusters) == 1:
            single_cluster = list(next(iter(plot_clusters.values())))
            canonical_candidate = sorted(single_cluster, key=_movie_score, reverse=True)[0]
            for em in empty_plot_movies:
                if _has_identity_evidence(canonical_candidate, em):
                    single_cluster.append(em)
                else:
                    discarded_no_evidence += 1
                    clusters.append([em])
            clusters.append(single_cluster)
        else:
            for c in plot_clusters.values():
                clusters.append(c)
            for em in empty_plot_movies:
                discarded_no_evidence += 1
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

    if discarded_no_evidence > 0:
        logger.info(
            "Deduplicación: %d candidatas sin sinopsis conservadas sin fusionar "
            "por falta de evidencia de identidad.",
            discarded_no_evidence,
        )

    return canonical_id_map, duplicate_ids, audits
