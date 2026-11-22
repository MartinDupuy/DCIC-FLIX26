"""Reglas de integridad referencial: detección de huérfanas y resolución de votos colisionados."""

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from flix_common.contracts.audit import AnomalyType, AuditEntry

from rules.audit_builder import build_audit_entry
from rules.reviews import normalize_review_date


def find_orphan_reviews(
    reviews: list[dict[str, Any]],
    valid_movie_ids: set[str],
    run_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[str], list[AuditEntry]]:
    """Identifica y separa reseñas huérfanas cuyo movie_id no existe en las películas válidas.

    Devuelve:
    - surviving_reviews: reseñas válidas no huérfanas.
    - orphan_ids_to_delete: IDs de reseñas huérfanas a purgar.
    - audit_entries: registros de auditoría ORPHAN_REVIEW generados.
    """
    surviving: list[dict[str, Any]] = []
    orphan_ids: list[str] = []
    audits: list[AuditEntry] = []

    for r in reviews:
        rev_id = str(r.get("_id") or r.get("id"))
        raw_movie_id = str(r.get("movie_id") or "")

        if raw_movie_id not in valid_movie_ids:
            orphan_ids.append(rev_id)
            audits.append(
                build_audit_entry(
                    entity_type="review",
                    entity_id=rev_id,
                    anomaly_type=AnomalyType.ORPHAN_REVIEW,
                    description=(
                        f"Reseña huérfana referenciando movie_id inexistente: {raw_movie_id}"
                    ),
                    before={"movie_id": raw_movie_id},
                    after=None,
                    run_id=run_id,
                )
            )
        else:
            surviving.append(r)

    return surviving, orphan_ids, audits


def _review_tiebreaker_key(r: dict[str, Any]) -> tuple[datetime, int, str]:
    """Clave de ordenamiento para seleccionar el voto más reciente y completo.

    1. Fecha normalizada descendente (la más reciente tiene prioridad).
    2. Rating presente vs null.
    3. ID determinístico.
    """
    raw_date = r.get("date")
    norm_date, _ = normalize_review_date(raw_date)
    dt = norm_date or datetime.min.replace(tzinfo=UTC)

    has_rating = 1 if r.get("rating") is not None else 0
    rev_id = str(r.get("_id") or r.get("id") or "")

    return (dt, has_rating, rev_id)


def resolve_vote_collisions(
    reviews: list[dict[str, Any]],
    run_id: str | None = None,
) -> tuple[list[dict[str, Any]], list[str], list[AuditEntry]]:
    """Resuelve colisiones de múltiples votos de un usuario para una misma película.

    Preserva el voto con la fecha más reciente (o mayor completitud) y descarta los duplicados.

    Devuelve:
    - surviving_reviews: lista con un único voto por par (user_id, movie_id).
    - duplicate_ids_to_delete: lista de IDs de reseñas duplicadas a eliminar.
    - audit_entries: registros de auditoría DUPLICATE_REVIEW generados.
    """
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)

    for r in reviews:
        user_id = str(r.get("user_id") or "")
        movie_id = str(r.get("movie_id") or "")
        groups[(user_id, movie_id)].append(r)

    surviving: list[dict[str, Any]] = []
    duplicate_ids: list[str] = []
    audits: list[AuditEntry] = []

    for (user_id, movie_id), group in groups.items():
        if len(group) == 1:
            surviving.append(group[0])
            continue

        # Ordenar por fecha descendente y completitud
        sorted_group = sorted(group, key=_review_tiebreaker_key, reverse=True)
        canonical_review = sorted_group[0]
        canonical_id = str(canonical_review.get("_id") or canonical_review.get("id"))
        surviving.append(canonical_review)

        for dup in sorted_group[1:]:
            dup_id = str(dup.get("_id") or dup.get("id"))
            duplicate_ids.append(dup_id)

            audits.append(
                build_audit_entry(
                    entity_type="review",
                    entity_id=dup_id,
                    anomaly_type=AnomalyType.DUPLICATE_REVIEW,
                    description=(
                        f"Voto colisionado del usuario {user_id} para movie {movie_id}; "
                        f"conservando versión más reciente ({canonical_id})"
                    ),
                    before={
                        "review_id": dup_id,
                        "date": str(dup.get("date")),
                        "rating": dup.get("rating"),
                    },
                    after={"canonical_review_id": canonical_id},
                    run_id=run_id,
                )
            )

    return surviving, duplicate_ids, audits
