"""Reglas determinísticas de normalización para películas (movies)."""

import re
from typing import Any

from flix_common.contracts.audit import AnomalyType, AuditEntry
from flix_common.contracts.data_writer import MovieUpdateFields

from rules.audit_builder import build_audit_entry

YEAR_MIN = 1880
YEAR_MAX = 2100


def normalize_title(raw_title: Any) -> tuple[str, bool]:
    """Limpia espacios espurios y caracteres superfluos en el título."""
    is_non_str = not isinstance(raw_title, str)
    str_val = str(raw_title or "") if is_non_str else raw_title
    clean = re.sub(r"\s+", " ", str_val).strip()
    is_anomalous = is_non_str or (clean != raw_title)
    return clean or "Untitled", is_anomalous


def normalize_year(raw_year: Any) -> tuple[int | None, bool]:
    """Normaliza años corruptos (ej. '1994', '2015è', rangos) a un entero entre 1880 y 2100."""
    if raw_year is None:
        return None, True

    if isinstance(raw_year, int):
        if YEAR_MIN <= raw_year <= YEAR_MAX:
            return raw_year, False
        if raw_year < 0 and YEAR_MIN <= abs(raw_year) <= YEAR_MAX:
            return abs(raw_year), True
        return None, True

    # Si es float, string o similar
    str_val = str(raw_year).strip()
    # Buscar primer bloque de 4 dígitos
    match = re.search(r"(\d{4})", str_val)
    if match:
        extracted = int(match.group(1))
        if YEAR_MIN <= extracted <= YEAR_MAX:
            is_anomalous = raw_year != extracted
            return extracted, is_anomalous

    return None, True


def normalize_runtime(raw_runtime: Any) -> tuple[int | None, bool]:
    """Homogeneiza la duración en minutos enteros positivos (ej. '120 min', '-90')."""
    if raw_runtime is None:
        return None, False

    if isinstance(raw_runtime, int):
        if raw_runtime > 0:
            return raw_runtime, False
        if raw_runtime < 0:
            return abs(raw_runtime), True
        return None, True

    # Si es string (ej. '120 min', '95 mins', ' 105 ')
    match = re.search(r"(\d+)", str(raw_runtime))
    if match:
        val = int(match.group(1))
        if val > 0:
            return val, True

    return None, True


def normalize_genres(raw_genres: Any) -> tuple[list[str], bool]:
    """Normaliza géneros a una lista limpia de strings descompuesta y sin duplicados."""
    if raw_genres is None:
        return [], True

    items: list[str] = []
    if isinstance(raw_genres, str):
        # Separar por comas
        for part in raw_genres.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in items:
                items.append(cleaned)
        return items, True

    if isinstance(raw_genres, list):
        is_anomalous = False
        for elem in raw_genres:
            if not isinstance(elem, str):
                is_anomalous = True
                elem = str(elem)
            # Puede contener comas adentro de un elemento
            for part in elem.split(","):
                cleaned = part.strip()
                if cleaned != part:
                    is_anomalous = True
                if cleaned and cleaned not in items:
                    items.append(cleaned)
                elif cleaned in items:
                    is_anomalous = True
        if len(items) != len(raw_genres):
            is_anomalous = True
        return items, is_anomalous

    return [], True


def normalize_imdb_rating(raw_imdb: Any) -> tuple[float | None, bool]:
    """Normaliza la calificación IMDb a un flotante entre 0.0 y 10.0.

    Reglas:
    - Si no existe (None), no hay calificación y no se audita anomalía (None, False).
    - Si viene en dict {'rating': ..., 'votes': ...}:
      - rating ausente o vacío -> no recuperable, anómalo (None, True).
      - 0.0 <= val <= 10.0:
        - si era string numérico -> anómalo por tipo (val, True).
        - si era float o int -> válido, no anómalo (val, False).
      - 10.0 < val <= 100.0 y val != 14.5 -> escala 0-100 dividida por 10 (val / 10.0, True).
      - centinela negativo (< 0), val == 14.5 o > 100 -> no recuperable (None, True).
    """
    if raw_imdb is None:
        return None, False

    target_val = raw_imdb
    if isinstance(raw_imdb, dict):
        target_val = raw_imdb.get("rating")
        if target_val is None or target_val == "":
            return None, True

    if target_val is None or target_val == "":
        return None, False

    try:
        val = float(str(target_val).strip())
    except (ValueError, TypeError):
        return None, True

    if 0.0 <= val <= 10.0:
        val_rounded = round(val, 1)
        if isinstance(target_val, str):
            return val_rounded, True
        return val_rounded, False
    elif 10.0 < val <= 100.0 and val != 14.5:
        return round(val / 10.0, 1), True
    else:
        # Centinela negativo (< 0), valor 14.5 o superior a 100: no recuperable
        return None, True


def clean_movie(
    movie: dict[str, Any],
    run_id: str | None = None,
) -> tuple[MovieUpdateFields | None, list[str] | None, list[AuditEntry]]:
    """Aplica las reglas determinísticas a una película y genera las entradas de auditoría.

    Devuelve (campos_a_actualizar, campos_a_eliminar, entradas_de_auditoria). Si ningún campo
    requirió cambio, campos_a_actualizar es None y la lista de auditoría es vacía.
    """
    movie_id = str(movie.get("_id") or movie.get("id"))
    audits: list[AuditEntry] = []
    update_data: dict[str, Any] = {}
    unset_fields: list[str] = []

    # 1. Título
    raw_title = movie.get("title")
    clean_title, title_anom = normalize_title(raw_title)
    if title_anom:
        update_data["title"] = clean_title
        audits.append(
            build_audit_entry(
                entity_type="movie",
                entity_id=movie_id,
                anomaly_type=AnomalyType.INVALID_TITLE,
                description="Limpieza de espacios espurios en título de película",
                before={"title": raw_title},
                after={"title": clean_title},
                run_id=run_id,
            )
        )

    # 2. Año
    raw_year = movie.get("year")
    clean_year, year_anom = normalize_year(raw_year)
    if year_anom and clean_year is not None:
        update_data["year"] = clean_year
        audits.append(
            build_audit_entry(
                entity_type="movie",
                entity_id=movie_id,
                anomaly_type=AnomalyType.INVALID_YEAR,
                description=f"Normalización de año corrupto: {raw_year!r} -> {clean_year}",
                before={"year": raw_year},
                after={"year": clean_year},
                run_id=run_id,
            )
        )

    # 3. Duración (runtime)
    raw_runtime = movie.get("runtime")
    clean_runtime, runtime_anom = normalize_runtime(raw_runtime)
    if runtime_anom:
        if clean_runtime is not None:
            update_data["runtime"] = clean_runtime
        else:
            unset_fields.append("runtime")
        audits.append(
            build_audit_entry(
                entity_type="movie",
                entity_id=movie_id,
                anomaly_type=AnomalyType.INVALID_RUNTIME,
                description=f"Normalización de duración: {raw_runtime!r} -> {clean_runtime}",
                before={"runtime": raw_runtime},
                after={"runtime": clean_runtime},
                run_id=run_id,
            )
        )

    # 4. Géneros
    raw_genres = movie.get("genres")
    clean_genres, genres_anom = normalize_genres(raw_genres)
    if genres_anom:
        update_data["genres"] = clean_genres
        audits.append(
            build_audit_entry(
                entity_type="movie",
                entity_id=movie_id,
                anomaly_type=AnomalyType.UNFORMATTED_GENRES,
                description=(
                    "Homogeneización de géneros a lista estandarizada: "
                    f"{raw_genres!r} -> {clean_genres}"
                ),
                before={"genres": raw_genres},
                after={"genres": clean_genres},
                run_id=run_id,
            )
        )

    # 5. IMDb Rating
    raw_imdb = movie.get("imdb")
    clean_imdb, imdb_anom = normalize_imdb_rating(raw_imdb)
    if imdb_anom:
        raw_rating_val = raw_imdb.get("rating") if isinstance(raw_imdb, dict) else raw_imdb
        if clean_imdb is not None:
            update_data["imdb_rating"] = clean_imdb
        else:
            unset_fields.append("imdb.rating")
        audits.append(
            build_audit_entry(
                entity_type="movie",
                entity_id=movie_id,
                anomaly_type=AnomalyType.INVALID_RATING,
                description=f"Normalización de rating IMDb: {raw_rating_val!r} -> {clean_imdb}",
                before={"imdb.rating": raw_rating_val},
                after={"imdb.rating": clean_imdb} if clean_imdb is not None else None,
                run_id=run_id,
            )
        )

    if not update_data and not unset_fields:
        return None, None, []

    # MovieUpdateFields exige al menos un campo no-nulo en 'set'
    if not any(v is not None for v in update_data.values()):
        update_data["title"] = str(movie.get("title") or "Untitled")

    return (
        MovieUpdateFields(**update_data),
        (unset_fields if unset_fields else None),
        audits,
    )
