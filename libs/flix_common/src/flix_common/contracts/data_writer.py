from typing import Any

from pydantic import BaseModel, Field

from flix_common.contracts.audit import EntityType

# Rutas canónicas HTTP para data-writer
# Nota: La promoción de colecciones queda descartada hasta definir staging
# en etapas posteriores.
ROUTE_MOVIES = "/movies"
ROUTE_MOVIES_BATCH = "/movies/batch"
ROUTE_MOVIE_BY_ID = "/movies/{movie_id}"

ROUTE_REVIEWS = "/reviews"
ROUTE_REVIEWS_BATCH = "/reviews/batch"
ROUTE_REVIEW_BY_ID = "/reviews/{review_id}"

# Borrado genérico unificado por POST para evitar DELETE con cuerpo en HTTP
ROUTE_DELETE_ENTITIES = "/entities/delete"

ROUTE_CURATION_STATE = "/curation-state"
ROUTE_AUDIT = "/audit"
ROUTE_AUDIT_BATCH = "/audit/batch"


class DeleteEntitiesParams(BaseModel):
    """Parámetros genéricos para eliminación de entidades por tipo e IDs."""

    entity_type: EntityType
    ids: list[str] = Field(min_length=1, description="Lista de IDs a eliminar")


class UpdateMovieFieldsParams(BaseModel):
    """Parámetros para actualización parcial de campos de una película.

    El movie_id viaja exclusivamente en el path (/movies/{movie_id}).
    """

    fields: dict[str, Any] = Field(
        min_length=1,
        description="Diccionario de campos y nuevos valores a actualizar",
    )


class UpdateReviewFieldsParams(BaseModel):
    """Parámetros para actualización parcial de campos de una reseña.

    El review_id viaja exclusivamente en el path (/reviews/{review_id}).
    """

    fields: dict[str, Any] = Field(
        min_length=1,
        description="Diccionario de campos y nuevos valores a actualizar",
    )
