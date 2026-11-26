import math
from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, computed_field

from flix_common.contracts.audit import AnomalyType, EntityType

# Rutas canónicas HTTP para data-reader y catalog-service
ROUTE_MOVIES = "/movies"
ROUTE_MOVIES_BATCH = "/movies/batch"
ROUTE_COUNT_MOVIES = "/movies/count"
ROUTE_MOVIE_BY_ID = "/movies/{movie_id}"
ROUTE_CATALOG_CANDIDATES = "/candidates"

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

# Constante transversal de tope de lote para peticiones
MAX_BATCH_SIZE = 500

# ---------------------------------------------------------------------------
# Alias de tipos crudos para lectura tolerante a datos sucios (§4.B)
# ---------------------------------------------------------------------------
RawYear = int | str | None
RawRuntime = int | str | None
RawGenres = list[str] | str | None
RawRating = int | float | str | None
RawVotes = int | str | None
RawDate = datetime | str | None

T = TypeVar("T")


# ---------------------------------------------------------------------------
# Envoltorios de paginación y parámetros de consulta
# ---------------------------------------------------------------------------
class CursorParams(BaseModel):
    """Parámetros de consulta para paginación por cursor opaco."""

    model_config = ConfigDict(extra="forbid")

    after: str | None = Field(
        default=None,
        description="Cursor opaco que indica la posición de inicio",
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=MAX_BATCH_SIZE,
        description="Cantidad máxima de elementos a retornar",
    )


class CursorPage(BaseModel, Generic[T]):
    """Página de resultados basada en cursor opaco."""

    items: list[T]
    next_cursor: str | None = Field(
        default=None,
        description="Cursor opaco para la siguiente página, o None",
    )
    total: int | None = Field(
        default=None,
        description="Total general estimado u opcional",
    )


class PaginationParams(BaseModel):
    """Parámetros estándar de paginación por offset para vistas públicas."""

    model_config = ConfigDict(extra="forbid")

    page: int = Field(default=1, ge=1, description="Número de página (1-based)")
    page_size: int = Field(
        default=50,
        ge=1,
        le=MAX_BATCH_SIZE,
        description="Tamaño de página (máximo MAX_BATCH_SIZE elementos)",
    )


class OffsetPage(BaseModel, Generic[T]):
    """Página de resultados basada en offset para interfaces públicas."""

    items: list[T]
    total: int = Field(ge=0, description="Total de elementos coincidentes")
    page: int = Field(ge=1, description="Página actual")
    page_size: int = Field(ge=1, description="Tamaño de página solicitado")

    @computed_field
    def total_pages(self) -> int:
        if self.page_size <= 0:
            return 1
        return max(1, math.ceil(self.total / self.page_size))


MediaType = Literal["movie", "series"]


class MovieFilter(BaseModel):
    """Filtros para la búsqueda y listado del catálogo de películas."""

    genre: str | None = None
    title_search: str | None = None
    year_min: int | None = None
    year_max: int | None = None
    min_rating: float | None = None
    sort_by: str | None = None
    media_type: MediaType | None = None


class MoviesBatchParams(BaseModel):
    """Parámetros para obtener un lote de películas por sus IDs canónicos."""

    model_config = ConfigDict(extra="forbid")

    movie_ids: list[str] = Field(
        min_length=1,
        max_length=MAX_BATCH_SIZE,
        description="Lista de IDs canónicos de películas a recuperar",
    )


class ReviewsBatchParams(CursorParams):
    """Parámetros para obtener un lote de reseñas según filtro mediante cursor."""

    rating_is_null: bool | None = Field(
        default=None,
        description="Filtrar reseñas con calificación nula para imputación",
    )
    movie_id: str | None = None


class ReviewSortParams(BaseModel):
    """Parámetros de ordenamiento para listados de reseñas."""

    sort_by: Literal["date", "rating"] = "date"
    sort_dir: Literal["asc", "desc"] = "desc"


class UserFilterParams(PaginationParams):
    """Parámetros para búsqueda y listado de usuarios."""

    q: str | None = Field(
        default=None,
        description="Búsqueda por prefijo de user_id o nombre",
    )


class AuditDetailsParams(PaginationParams):
    """Parámetros para consultar el detalle de auditoría."""

    anomaly_type: AnomalyType | None = None
    entity_type: EntityType | None = None
    after: str | None = None
    limit: int | None = None


# ---------------------------------------------------------------------------
# Modelos de dominio de lectura (tolerantes a datos crudos, extra='ignore')
# ---------------------------------------------------------------------------
class MovieSummary(BaseModel):
    """Proyección liviana de película para listados, catálogos y lotes."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(description="Identificador único canónico de la película")
    title: str | None = None
    year: RawYear = None
    genres: RawGenres = None
    poster: str | None = None
    runtime: RawRuntime = None
    rated: str | None = None
    num_mflix_comments: int | None = None
    imdb_rating: RawRating = None
    imdb_votes: RawVotes = None
    directors: list[str] | str | None = None
    cast: list[str] | str | None = None
    plot: str | None = None


class MovieDetail(MovieSummary):
    """Detalle completo de película incluyendo sinopsis y equipo de producción."""

    plot: str | None = None
    fullplot: str | None = None
    cast: list[str] | None = None
    directors: list[str] | None = None
    writers: list[str] | None = None
    countries: list[str] | None = None


class ReviewItem(BaseModel):
    """Representación de una reseña en lecturas."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(description="Identificador único de la reseña")
    movie_id: str = Field(description="Identificador de la película asociada")
    user_id: str = Field(description="Identificador del usuario autor")
    user_name: str | None = None
    user_email: str | None = None
    rating: RawRating = None
    comment: str | None = None
    date: RawDate = None
    interaction_id: str | None = None


class UserSummary(BaseModel):
    """Perfil consolidado de usuario para selector y autenticación."""

    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(description="Identificador canónico del usuario")
    user_name: str | None = None
    user_email: str | None = None
    reviews_count: int = Field(
        default=0,
        ge=0,
        description="Cantidad total de reseñas emitidas",
    )


class CatalogCandidate(BaseModel):
    """Candidato del catálogo para el asistente conversacional cinéfilo."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(description="Identificador único canónico de la película")
    title: str = Field(description="Título de la película")
    year: int | None = Field(default=None, description="Año de estreno")
    genres: list[str] = Field(default_factory=list, description="Lista de géneros")
    imdb_rating: float | None = Field(default=None, description="Calificación IMDb")
    overview: str | None = Field(
        default=None,
        description="Sinopsis o resumen truncado a 300 caracteres",
    )
    poster: str | None = Field(default=None, description="URL del poster si está disponible")
