from typing import Any

from pydantic import BaseModel

from flix_common.contracts.audit import EntityType

# Nombres de operaciones RPC para data-writer
OP_UPSERT_MOVIE = "upsert_movie"
OP_UPSERT_MOVIES_BATCH = "upsert_movies_batch"
OP_DELETE_MOVIES = "delete_movies"
OP_UPSERT_REVIEW = "upsert_review"
OP_UPSERT_REVIEWS_BATCH = "upsert_reviews_batch"
OP_DELETE_REVIEWS = "delete_reviews"
OP_SET_CURATION_STATE = "set_curation_state"
OP_SAVE_AUDIT_ENTRY = "save_audit_entry"
OP_SAVE_AUDIT_ENTRIES_BATCH = "save_audit_entries_batch"
OP_UPDATE_MOVIE_FIELDS = "update_movie_fields"
OP_UPDATE_REVIEW_FIELDS = "update_review_fields"


class DeleteMoviesParams(BaseModel):
    """Parámetros para eliminación de películas por ID."""

    movie_ids: list[str]


class DeleteReviewsParams(BaseModel):
    """Parámetros para eliminación de reseñas por ID."""

    review_ids: list[str]


class DeleteEntitiesParams(BaseModel):
    """Parámetros genéricos para eliminación de entidades por tipo e ID."""

    entity_type: EntityType
    ids: list[str]


class UpdateMovieFieldsParams(BaseModel):
    """Parámetros para actualización parcial de campos de una película."""

    movie_id: str
    fields: dict[str, Any]


class UpdateReviewFieldsParams(BaseModel):
    """Parámetros para actualización parcial de campos de una reseña."""

    review_id: str
    fields: dict[str, Any]
