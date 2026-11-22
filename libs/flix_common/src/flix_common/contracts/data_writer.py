from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from flix_common.contracts.audit import EntityType
from flix_common.contracts.data_reader import MAX_BATCH_SIZE

# Rutas canónicas HTTP para data-writer
ROUTE_MOVIES = "/movies"
ROUTE_MOVIES_BATCH = "/movies/batch"
ROUTE_MOVIES_BULK_UPDATE = "/movies/bulk-update"
ROUTE_MOVIE_BY_ID = "/movies/{movie_id}"

ROUTE_REVIEWS = "/reviews"
ROUTE_REVIEWS_BATCH = "/reviews/batch"
ROUTE_REVIEWS_BULK_UPDATE = "/reviews/bulk-update"
ROUTE_REVIEWS_UPDATE_BY_FILTER = "/reviews/update-by-filter"
ROUTE_REVIEW_BY_ID = "/reviews/{review_id}"

ROUTE_DELETE_ENTITIES = "/entities/delete"
ROUTE_CURATION_STATE = "/curation-state"
ROUTE_AUDIT = "/audit"
ROUTE_AUDIT_BATCH = "/audit/batch"


# ---------------------------------------------------------------------------
# Respuestas estándar de operaciones de escritura
# ---------------------------------------------------------------------------
class BulkWriteResult(BaseModel):
    """Resultado estructurado de operaciones de actualización masiva."""

    matched_count: int = Field(ge=0, description="Documentos que coincidieron")
    modified_count: int = Field(ge=0, description="Documentos modificados")
    errors: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Errores parciales por índice si falló alguna operación",
    )


class DeleteEntitiesParams(BaseModel):
    """Parámetros genéricos para eliminación de entidades por tipo e IDs."""

    model_config = ConfigDict(extra="forbid")

    entity_type: EntityType
    ids: list[str] = Field(
        min_length=1,
        max_length=MAX_BATCH_SIZE,
        description="Lista de IDs a eliminar (máximo MAX_BATCH_SIZE)",
    )


class DeleteResult(BaseModel):
    """Resultado estructurado de una operación de eliminación masiva."""

    deleted_count: int = Field(ge=0, description="Cantidad de documentos eliminados")


# ---------------------------------------------------------------------------
# Modelos cerrados de mutación estricta para Películas (§5.1)
# ---------------------------------------------------------------------------
class MovieUpdateFields(BaseModel):
    """Campos permitidos para actualizar en una película durante la curación."""

    model_config = ConfigDict(extra="forbid", strict=True)

    title: str | None = Field(default=None, min_length=1)
    year: int | None = Field(default=None, ge=1880, le=2100)
    genres: list[str] | None = None
    runtime: int | None = Field(default=None, gt=0)
    imdb_rating: float | None = Field(default=None, ge=0.0, le=10.0)
    plot: str | None = None
    poster: str | None = None
    rated: str | None = None

    @model_validator(mode="after")
    def check_at_least_one_field(self) -> "MovieUpdateFields":
        if not any(v is not None for v in self.model_dump().values()):
            raise ValueError("El conjunto de campos a actualizar ('set') no puede estar vacío")
        return self


ALLOWED_MOVIE_UNSET_FIELDS: set[str] = {"runtime", "imdb.rating", "imdb"}


class BulkUpdateMovieItem(BaseModel):
    """Elemento individual de actualización de película dentro de un lote."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, description="ID canónico de la película")
    set: MovieUpdateFields = Field(description="Campos tipados a establecer")
    unset: list[str] | None = Field(
        default=None,
        description="Lista opcional de nombres de campos a eliminar",
    )

    @field_validator("unset")
    @classmethod
    def validate_unset_fields(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            invalid = set(v) - ALLOWED_MOVIE_UNSET_FIELDS
            if invalid:
                raise ValueError(
                    f"Campos no permitidos para unset en películas: {invalid}. "
                    f"Permitidos: {sorted(ALLOWED_MOVIE_UNSET_FIELDS)}"
                )
        return v


class BulkUpdateMoviesParams(BaseModel):
    """Lote de actualizaciones de películas acotado y validado."""

    model_config = ConfigDict(extra="forbid")

    items: list[BulkUpdateMovieItem] = Field(
        min_length=1,
        max_length=MAX_BATCH_SIZE,
        description="Lote de actualizaciones de películas",
    )

    @model_validator(mode="after")
    def check_unique_ids(self) -> "BulkUpdateMoviesParams":
        ids = [item.id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("No se permiten IDs duplicados en el lote")
        return self


class UpdateMovieFieldsParams(BaseModel):
    """Parámetros para actualización parcial de campos de una película vía PATCH."""

    model_config = ConfigDict(extra="forbid")

    fields: MovieUpdateFields


# ---------------------------------------------------------------------------
# Modelos cerrados de mutación estricta para Reseñas (§5.1 / §5.2)
# ---------------------------------------------------------------------------
class ReviewUpdateFields(BaseModel):
    """Campos permitidos para actualizar en una reseña durante la curación."""

    model_config = ConfigDict(extra="forbid")

    rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = None
    date: datetime | str | None = None
    movie_id: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def check_at_least_one_field(self) -> "ReviewUpdateFields":
        if not any(v is not None for v in self.model_dump().values()):
            raise ValueError("El conjunto de campos a actualizar ('set') no puede estar vacío")
        return self


ALLOWED_REVIEW_UNSET_FIELDS: set[str] = {"date"}


class BulkUpdateReviewItem(BaseModel):
    """Elemento individual de actualización de reseña dentro de un lote."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, description="ID único de la reseña")
    set: ReviewUpdateFields | None = Field(default=None, description="Campos tipados a actualizar")
    unset: list[str] | None = Field(
        default=None,
        description="Lista opcional de nombres de campos a eliminar",
    )

    @field_validator("unset")
    @classmethod
    def validate_unset_fields(cls, v: list[str] | None) -> list[str] | None:
        if v is not None:
            invalid = set(v) - ALLOWED_REVIEW_UNSET_FIELDS
            if invalid:
                raise ValueError(
                    f"Campos no permitidos para unset en reseñas: {invalid}. "
                    f"Permitidos: {sorted(ALLOWED_REVIEW_UNSET_FIELDS)}"
                )
        return v

    @model_validator(mode="after")
    def check_at_least_set_or_unset(self) -> "BulkUpdateReviewItem":
        if self.set is None and not self.unset:
            raise ValueError(
                "Debe especificarse al menos 'set' o 'unset' en la actualización de la reseña"
            )
        return self


class BulkUpdateReviewsParams(BaseModel):
    """Lote de actualizaciones de reseñas acotado y validado."""

    model_config = ConfigDict(extra="forbid")

    items: list[BulkUpdateReviewItem] = Field(
        min_length=1,
        max_length=MAX_BATCH_SIZE,
        description="Lote de actualizaciones de reseñas",
    )

    @model_validator(mode="after")
    def check_unique_ids(self) -> "BulkUpdateReviewsParams":
        ids = [item.id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("No se permiten IDs duplicados en el lote")
        return self


class UpdateReviewFieldsParams(BaseModel):
    """Parámetros para actualización parcial de una reseña vía PATCH."""

    model_config = ConfigDict(extra="forbid")

    fields: ReviewUpdateFields


# ---------------------------------------------------------------------------
# Reapuntado de reseñas (fusión de películas duplicadas)
# ---------------------------------------------------------------------------
class MovieRepointMapping(BaseModel):
    """Mapeo individual para reapuntar reseñas a la película canónica."""

    model_config = ConfigDict(extra="forbid")

    old_movie_id: str = Field(
        min_length=1,
        description="ID de la película duplicada a reemplazar",
    )
    canonical_movie_id: str = Field(
        min_length=1,
        description="ID canónico de destino",
    )

    @model_validator(mode="after")
    def check_different_ids(self) -> "MovieRepointMapping":
        if self.old_movie_id == self.canonical_movie_id:
            raise ValueError("old_movie_id y canonical_movie_id deben ser distintos")
        return self


class RepointReviewsParams(BaseModel):
    """Parámetros para reapuntar lotes de reseñas asociadas a películas fusionadas."""

    model_config = ConfigDict(extra="forbid")

    mappings: list[MovieRepointMapping] = Field(
        min_length=1,
        max_length=MAX_BATCH_SIZE,
        description="Lista de pares de reapuntado de películas",
    )

    @model_validator(mode="after")
    def validate_mappings(self) -> "RepointReviewsParams":
        olds = [m.old_movie_id for m in self.mappings]
        canonicals = {m.canonical_movie_id for m in self.mappings}

        # Rechazar old_movie_id repetidos
        if len(olds) != len(set(olds)):
            raise ValueError("No se permiten old_movie_id duplicados en el lote de reapuntado")

        # Rechazar que un canonical aparezca como old (evita cadenas A -> B y B -> C)
        for old in olds:
            if old in canonicals:
                raise ValueError(
                    f"Conflicto de reapuntado encadenado: '{old}' figura como origen "
                    "y destino en el mismo lote"
                )
        return self


class RepointResult(BaseModel):
    """Resultado del reapuntado de reseñas."""

    total_mappings_processed: int = Field(ge=0)
    reviews_repointed_count: int = Field(ge=0)
    details: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Detalle de cantidad de reseñas reapuntadas por cada mapeo",
    )
