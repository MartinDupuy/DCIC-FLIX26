from typing import Any

from pydantic import BaseModel, Field

from flix_common.contracts.audit import EntityType

# Nombres de operaciones RPC para data-reader
OP_GET_MOVIES = "get_movies"
OP_GET_MOVIE_BY_ID = "get_movie_by_id"
OP_GET_REVIEWS = "get_reviews"
OP_GET_REVIEWS_BY_USER = "get_reviews_by_user"
OP_GET_USERS = "get_users"
OP_GET_USER_BY_ID = "get_user_by_id"
OP_GET_CURATION_STATE = "get_curation_state"
OP_GET_AUDIT_SUMMARY = "get_audit_summary"
OP_GET_AUDIT_DETAILS = "get_audit_details"
OP_GET_MOVIES_BATCH = "get_movies_batch"
OP_GET_REVIEWS_BATCH = "get_reviews_batch"
OP_COUNT_MOVIES = "count_movies"
OP_COUNT_REVIEWS = "count_reviews"
OP_GET_GENRES = "get_genres"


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


class MovieByIdParams(BaseModel):
    """Parámetros para obtener una película por ID."""

    movie_id: str


class ReviewsByMovieParams(PaginationParams):
    """Parámetros para listar reseñas de una película con paginación."""

    movie_id: str


class ReviewsByUserParams(PaginationParams):
    """Parámetros para listar reseñas de un usuario con paginación."""

    user_id: str


class UserByIdParams(BaseModel):
    """Parámetros para obtener un usuario por ID."""

    user_id: str


class MoviesBatchParams(BaseModel):
    """Parámetros para obtener un lote de películas por sus IDs."""

    movie_ids: list[str]


class ReviewsBatchParams(PaginationParams):
    """Parámetros para obtener un lote de reseñas según filtro."""

    filter: dict[str, Any] = Field(default_factory=dict)


class AuditDetailsParams(PaginationParams):
    """Parámetros para consultar el detalle de auditoría."""

    anomaly_type: str | None = None
    entity_type: EntityType | None = None
