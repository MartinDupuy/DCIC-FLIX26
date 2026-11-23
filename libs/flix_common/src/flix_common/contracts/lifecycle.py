from pydantic import BaseModel, Field

from flix_common.messaging import (
    RK_CLEANING_DONE,
    RK_CLEANING_PROGRESS,
    RK_DATA_READY,
    RK_RECOMMENDER_READY,
    RK_REVIEW_PERSISTED,
    BaseMessage,
)


class CleaningProgressPayload(BaseModel):
    """Carga útil para el evento de progreso de curación/limpieza."""

    phase: str = Field(description="Fase actual del proceso de curación")
    progress_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Porcentaje de avance total estimado (0.0 a 100.0)",
    )
    detail: str = Field(default="", description="Detalle descriptivo de la acción en curso")


class CleaningProgressEvent(BaseMessage):
    """Publicado periódicamente por cleaning-agent durante la curación."""

    source: str = "cleaning-agent"
    event_type: str = RK_CLEANING_PROGRESS
    payload: CleaningProgressPayload


class CleaningDonePayload(BaseModel):
    """Carga útil para la finalización del saneamiento determinístico."""

    total_movies_cleaned: int
    total_reviews_cleaned: int
    duration_s: float


class CleaningDoneEvent(BaseMessage):
    """Publicado por cleaning-agent al concluir las reglas determinísticas."""

    source: str = "cleaning-agent"
    event_type: str = RK_CLEANING_DONE
    payload: CleaningDonePayload


class DataReadyPayload(BaseModel):
    """Carga útil para la señal de datos listos (curación finalizada)."""

    total_movies: int
    total_reviews: int
    curation_duration_s: float


class DataReadyEvent(BaseMessage):
    """Publicado por cleaning-agent cuando los datos están listos."""

    source: str = "cleaning-agent"
    event_type: str = RK_DATA_READY
    payload: DataReadyPayload


class RecommenderReadyPayload(BaseModel):
    """Carga útil emitida tras la indexación del recomendador."""

    index_size: int
    indexing_duration_s: float
    total_movies: int | None = None
    total_users: int | None = None
    data_version: str | None = None


class RecommenderReadyEvent(BaseMessage):
    """Publicado por recommender-service al confirmar su operatividad."""

    source: str = "recommender-service"
    event_type: str = RK_RECOMMENDER_READY
    payload: RecommenderReadyPayload


class ReviewPersistedPayload(BaseModel):
    """Carga útil emitida tras persistir una reseña en MongoDB."""

    review_id: str
    movie_id: str
    user_id: str
    rating: int = Field(ge=1, le=5)


class ReviewPersistedEvent(BaseMessage):
    """Publicado por data-writer al confirmar la persistencia de una reseña."""

    source: str = "data-writer"
    event_type: str = RK_REVIEW_PERSISTED
    payload: ReviewPersistedPayload
