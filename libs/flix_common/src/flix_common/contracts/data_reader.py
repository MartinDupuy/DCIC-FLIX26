from typing import Any

from pydantic import BaseModel, Field

from flix_common.contracts.audit import EntityType

# Rutas canónicas HTTP para data-reader
# NOTA: Las rutas estáticas (/batch, /count) se declaran antes de /{param}
# para evitar que FastAPI capture subrutas como parámetros de path.
ROUTE_MOVIES = "/movies"
ROUTE_MOVIES_BATCH = "/movies/batch"
ROUTE_COUNT_MOVIES = "/movies/count"
ROUTE_MOVIE_BY_ID = "/movies/{movie_id}"

ROUTE_GENRES = "/genres"

ROUTE_REVIEWS = "/reviews"
ROUTE_REVIEWS_BATCH = "/reviews/batch"
ROUTE_COUNT_REVIEWS = "/reviews/count"
ROUTE_REVIEWS_BY_MOVIE = "/movies/{movie_id}/reviews"
ROUTE_REVIEWS_BY_USER = "/users/{user_id}/reviews"

ROUTE_USERS = "/users"
ROUTE_USER_BY_ID = "/users/{user_id}"

ROUTE_CURATION_STATE = "/curation-state"
ROUTE_AUDIT_SUMMARY = "/audit/summary"
ROUTE_AUDIT_DETAILS = "/audit/details"


class PaginationParams(BaseModel):
    """Parámetros estándar de paginación para consultas de lectura."""

    page: int = Field(default=1, ge=1, description="Número de página (1-based)")
    page_size: int = Field(
        default=50,
        ge=1,
        le=200,
        description="Tamaño de página (máximo 200 elementos)",
    )


class MovieFilter(BaseModel):
    """Filtros para la búsqueda y listado del catálogo de películas."""

    genre: str | None = None
    title_search: str | None = None
    year_min: int | None = None
    year_max: int | None = None


class MoviesBatchParams(BaseModel):
    """Parámetros para obtener un lote de películas por sus IDs."""

    movie_ids: list[str] = Field(
        min_length=1,
        description="Lista de IDs de películas a recuperar",
    )


class ReviewsBatchParams(PaginationParams):
    """Parámetros para obtener un lote de reseñas según filtro."""

    filter: dict[str, Any] = Field(default_factory=dict)


class AuditDetailsParams(PaginationParams):
    """Parámetros para consultar el detalle de auditoría."""

    anomaly_type: str | None = None
    entity_type: EntityType | None = None
