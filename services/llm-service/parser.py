"""Módulo para parseo, sanitización y validación estricta de respuestas del LLM."""

import json
from collections import Counter
from typing import Any

from flix_common.contracts.llm import (
    ImputationFailure,
    ImputationFailureReason,
    ImputedRating,
    LlmImputationResponsePayload,
    ReviewForImputation,
)

MAX_JUSTIFICATION_LENGTH = 200


def truncate_at_word_boundary(text: str, max_length: int = MAX_JUSTIFICATION_LENGTH) -> str:
    """Trunca el texto a un máximo de caracteres respetando el límite de palabra."""
    cleaned = " ".join(text.strip().split())
    if len(cleaned) <= max_length:
        return cleaned

    # Cortar en límite de palabra dejando espacio para puntos suspensivos
    limit = max_length - 3
    truncated = cleaned[:limit].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    if not truncated:
        truncated = cleaned[:limit]
    return f"{truncated}..."


def parse_imputation_response(
    raw_text: str,
    requested_reviews: list[ReviewForImputation],
    batch_id: str,
) -> LlmImputationResponsePayload:
    """Parsea y valida la salida JSON estructurada del LLM contra el lote solicitado.

    Garantiza cobertura disjunta y exhaustiva de todos los review_ids pedidos.
    """
    requested_ids_order = [r.review_id for r in requested_reviews]
    requested_ids_set = set(requested_ids_order)

    # 1. Parseo inicial de JSON
    parsed_items: list[Any] = []
    try:
        data = json.loads(raw_text.strip())
        if isinstance(data, list):
            parsed_items = data
        else:
            raise TypeError("La respuesta JSON del modelo no es una lista")
    except (json.JSONDecodeError, TypeError, ValueError) as e:
        # Fallo global de sintaxis JSON: todas las reseñas solicitadas quedan como UNPARSEABLE
        failed = [
            ImputationFailure(
                review_id=rid,
                reason=ImputationFailureReason.UNPARSEABLE,
                detail=f"Salida del LLM no es un JSON estructurado válido: {e}",
            )
            for rid in requested_ids_order
        ]
        return LlmImputationResponsePayload(
            batch_id=batch_id,
            results=[],
            failed=failed,
        )

    # 2. Análisis de frecuencias para detectar duplicados en la respuesta del modelo
    counts = Counter(
        item.get("review_id")
        for item in parsed_items
        if isinstance(item, dict) and item.get("review_id") in requested_ids_set
    )
    duplicate_ids = {rid for rid, count in counts.items() if count > 1}

    # 3. Mapear items únicos válidos (ignorando review_ids no solicitados)
    items_by_id: dict[str, dict[str, Any]] = {}
    for item in parsed_items:
        if not isinstance(item, dict):
            continue
        rid = item.get("review_id")
        if rid in requested_ids_set and rid not in duplicate_ids:
            items_by_id[rid] = item

    results: list[ImputedRating] = []
    failed: list[ImputationFailure] = []

    # 4. Evaluación exhaustiva en el orden del lote solicitado
    for rid in requested_ids_order:
        # Caso A: ID duplicado en la respuesta del modelo
        if rid in duplicate_ids:
            failed.append(
                ImputationFailure(
                    review_id=rid,
                    reason=ImputationFailureReason.UNPARSEABLE,
                    detail="review_id duplicado en la salida del modelo",
                )
            )
            continue

        # Caso B: ID omitido por el modelo
        if rid not in items_by_id:
            failed.append(
                ImputationFailure(
                    review_id=rid,
                    reason=ImputationFailureReason.UNPARSEABLE,
                    detail="Reseña omitida por el modelo en su respuesta",
                )
            )
            continue

        item = items_by_id[rid]
        rating_val = item.get("rating")
        raw_justification = str(item.get("justification") or "")
        justification = truncate_at_word_boundary(raw_justification, MAX_JUSTIFICATION_LENGTH)

        # Validación estricta: excluir booleanos explícitamente (en Python bool es subclase de int)
        if isinstance(rating_val, bool):
            failed.append(
                ImputationFailure(
                    review_id=rid,
                    reason=ImputationFailureReason.UNPARSEABLE,
                    detail=f"Rating inválido de tipo booleano: {rating_val}",
                )
            )
            continue

        # Caso C: Rating nulo intencional (reseña ambigua o neutra)
        if rating_val is None:
            failed.append(
                ImputationFailure(
                    review_id=rid,
                    reason=ImputationFailureReason.AMBIGUOUS,
                    detail=justification or "Texto ambiguo o sin señal concluyente de sentimiento",
                )
            )
            continue

        # Caso D: Rating entero válido entre 1 y 5
        if isinstance(rating_val, int) and 1 <= rating_val <= 5:
            results.append(
                ImputedRating(
                    review_id=rid,
                    rating=rating_val,
                    justification=justification
                    or "Calificación inferida a partir del texto de la crítica.",
                )
            )
            continue

        # Caso E: Rating inválido (float, string, entero fuera de rango)
        failed.append(
            ImputationFailure(
                review_id=rid,
                reason=ImputationFailureReason.UNPARSEABLE,
                detail=f"Rating fuera de rango 1..5 o formato no entero: {rating_val}",
            )
        )

    return LlmImputationResponsePayload(
        batch_id=batch_id,
        results=results,
        failed=failed,
    )
