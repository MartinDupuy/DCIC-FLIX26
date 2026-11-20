"""Reglas determinísticas de normalización para reseñas (reviews)."""

import re
from datetime import UTC, datetime
from typing import Any

from flix_common.contracts.audit import AnomalyType, AuditEntry
from flix_common.contracts.data_writer import ReviewUpdateFields

from rules.audit_builder import build_audit_entry

TRASH_PATTERNS = {
    "",
    "...",
    "..",
    ".",
    "none",
    "null",
    "test",
    "n/a",
    "na",
    "-",
    "--",
    "---",
    "asdf",
    "prueba",
    "no comment",
    "sin comentario",
}


def is_trash_review(raw_comment: Any) -> bool:
    """Detecta si un comentario es espurio, vacío o un placeholder sin valor semántico."""
    if raw_comment is None:
        return True

    text = str(raw_comment).strip()
    if not text:
        return True

    lower = text.lower()
    if lower in TRASH_PATTERNS:
        return True

    # Puntos suspensivos o caracteres repetidos no alfanuméricos (ej. '.....', '???')
    return bool(re.fullmatch(r"^[^\w\s]+$", text))


def normalize_review_date(raw_date: Any) -> tuple[datetime | None, bool]:
    """Convierte representaciones de fecha heterogéneas a datetime con zona horaria UTC."""
    if raw_date is None:
        return None, True

    # Caso 1: ya es datetime
    if isinstance(raw_date, datetime):
        if raw_date.tzinfo is None:
            return raw_date.replace(tzinfo=UTC), True
        return raw_date.astimezone(UTC), False

    # Caso 2: dict estilo MongoDB {'$date': ...}
    if isinstance(raw_date, dict):
        date_val = raw_date.get("$date")
        if date_val:
            return normalize_review_date(date_val)
        return None, True

    # Caso 3: timestamp numérico (milisegundos o segundos)
    if isinstance(raw_date, (int, float)):
        try:
            # Si es mayor a 10**11, asumimos milisegundos
            ts = raw_date / 1000.0 if raw_date > 1e11 else float(raw_date)
            return datetime.fromtimestamp(ts, tz=UTC), True
        except (ValueError, OSError):
            return None, True

    # Caso 4: cadena ISO o formateada
    if isinstance(raw_date, str):
        clean_str = raw_date.strip()
        try:
            # Intentar fromisoformat (soporta Z en Python 3.11+)
            dt = datetime.fromisoformat(clean_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            return dt.astimezone(UTC), True
        except ValueError:
            pass

        # Formatos comunes adicionales (YYYY-MM-DD, etc.)
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
            try:
                dt = datetime.strptime(clean_str, fmt).replace(tzinfo=UTC)
                return dt, True
            except ValueError:
                continue

    return None, True


def normalize_review_rating(raw_rating: Any) -> tuple[int | None, bool, bool]:
    """Evalúa la calificación de la reseña.

    Devuelve (rating_int, is_missing, is_invalid).
    - rating_int: entero de 1 a 5 si se pudo obtener, o None.
    - is_missing: True si no tiene calificación y requiere imputación por el LLM.
    - is_invalid: True si el valor crudo era de tipo incorrecto o fuera de rango.
    """
    if raw_rating is None or raw_rating == "":
        return None, True, False

    # Entero en rango
    if isinstance(raw_rating, int) and not isinstance(raw_rating, bool):
        if 1 <= raw_rating <= 5:
            return raw_rating, False, False
        return None, True, True

    # Flotante o cadena convertible
    try:
        val = float(str(raw_rating).strip())
        val_rounded = round(val)
        if 1 <= val_rounded <= 5:
            return val_rounded, False, True
        return None, True, True
    except (ValueError, TypeError):
        return None, True, True


def clean_review_deterministic(
    review: dict[str, Any],
    run_id: str | None = None,
) -> tuple[ReviewUpdateFields | None, list[AuditEntry], bool]:
    """Aplica saneamiento determinístico a una reseña (fechas, detección de basura y rating).

    Devuelve (campos_actualizar, auditorias, es_basura).
    Si es_basura es True, la reseña debe ser eliminada mediante delete_entities.
    """
    review_id = str(review.get("_id") or review.get("id"))
    audits: list[AuditEntry] = []
    update_data: dict[str, Any] = {}

    raw_text = review.get("text") or review.get("comment")

    # 1. Detección de reseña basura
    if is_trash_review(raw_text):
        audits.append(
            build_audit_entry(
                entity_type="review",
                entity_id=review_id,
                anomaly_type=AnomalyType.UNRESOLVABLE_RATING,
                description="Reseña con comentario vacío o espurio identificada para purga",
                before={"text": raw_text},
                after=None,
                run_id=run_id,
            )
        )
        return None, audits, True

    # 2. Normalización de fecha
    raw_date = review.get("date")
    clean_date, date_anom = normalize_review_date(raw_date)
    if date_anom and clean_date is not None:
        update_data["date"] = clean_date
        audits.append(
            build_audit_entry(
                entity_type="review",
                entity_id=review_id,
                anomaly_type=AnomalyType.INVALID_YEAR,  # fecha anómala
                description=f"Normalización de fecha heterogénea: {raw_date!r} -> {clean_date.isoformat()}",
                before={"date": str(raw_date)},
                after={"date": clean_date.isoformat()},
                run_id=run_id,
            )
        )

    # 3. Normalización preliminar de rating si venía como float o cadena
    raw_rating = review.get("rating")
    clean_rating, is_missing, is_invalid = normalize_review_rating(raw_rating)
    if is_invalid and clean_rating is not None:
        update_data["rating"] = clean_rating
        audits.append(
            build_audit_entry(
                entity_type="review",
                entity_id=review_id,
                anomaly_type=AnomalyType.INVALID_RATING,
                description=f"Normalización de rating de reseña: {raw_rating!r} -> {clean_rating}",
                before={"rating": raw_rating},
                after={"rating": clean_rating},
                run_id=run_id,
            )
        )
    elif is_missing:
        # Queda pendiente para la fase de imputación (LLM)
        pass

    if not update_data:
        return None, audits, False

    return ReviewUpdateFields(**update_data), audits, False
