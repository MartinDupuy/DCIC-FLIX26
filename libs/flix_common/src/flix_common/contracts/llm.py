from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from flix_common.messaging import BaseMessage

# Parámetros operativos para el canal de imputación
IMPUTATION_MAX_BATCH_SIZE = 50
IMPUTATION_MAX_TEXT_LENGTH = 4000
IMPUTATION_MAX_JUSTIFICATION_LENGTH = 1000

# Códigos estándar de error para fallos globales de lote LLM
LLM_ERR_UNAVAILABLE = "UNAVAILABLE"
LLM_ERR_TIMEOUT = "TIMEOUT"
LLM_ERR_INTERNAL = "INTERNAL"


class ImputationFailureReason(StrEnum):
    """Motivos estandarizados de imposibilidad de imputación de rating."""

    PROVIDER_ERROR = "PROVIDER_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    UNPARSEABLE = "UNPARSEABLE"
    AMBIGUOUS = "AMBIGUOUS"


class ReviewForImputation(BaseModel):
    """Reseña individual cuyo rating es null y requiere inferencia semántica."""

    review_id: str
    review_text: str = Field(
        min_length=1,
        max_length=IMPUTATION_MAX_TEXT_LENGTH,
        description="Texto de la reseña a evaluar por el LLM",
    )
    movie_title: str | None = Field(
        default=None,
        description="Título de la película si se encuentra disponible para contexto",
    )


class ImputedRating(BaseModel):
    """Resultado exitoso de imputación de rating para una reseña."""

    review_id: str
    rating: int = Field(ge=1, le=5, description="Calificación entera inferida de 1 a 5")
    justification: str = Field(
        min_length=1,
        max_length=IMPUTATION_MAX_JUSTIFICATION_LENGTH,
        description="Justificación semántica generada por el LLM para auditoría",
    )


class ImputationFailure(BaseModel):
    """Detalle de una reseña que no pudo ser imputada en el lote."""

    review_id: str
    reason: ImputationFailureReason
    detail: str = Field(default="", description="Detalle técnico legible del fallo")


class LlmImputationRequestPayload(BaseModel):
    """Carga útil de la solicitud de imputación por lotes enviada por cleaning-agent."""

    batch_id: str
    reviews: list[ReviewForImputation] = Field(
        min_length=1,
        max_length=IMPUTATION_MAX_BATCH_SIZE,
        description="Lote de reseñas a imputar (máx 50)",
    )

    @model_validator(mode="after")
    def validate_unique_review_ids(self) -> "LlmImputationRequestPayload":
        ids = [r.review_id for r in self.reviews]
        if len(ids) != len(set(ids)):
            raise ValueError("review_ids duplicados dentro del lote de solicitud")
        return self


class LlmImputationRequest(BaseMessage):
    """Mensaje publicado en la cola 'llm.requests' por cleaning-agent."""

    source: str = "cleaning-agent"
    event_type: str = "llm.imputation.request"
    payload: LlmImputationRequestPayload


class LlmImputationResponsePayload(BaseModel):
    """Carga útil de la respuesta de imputación por lotes enviada por llm-service."""

    batch_id: str
    provider: str | None = Field(default=None, description="Proveedor LLM que procesó el lote")
    model: str | None = Field(default=None, description="Modelo LLM que procesó el lote")
    results: list[ImputedRating] = Field(default_factory=list)
    failed: list[ImputationFailure] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_disjoint_and_unique_ids(self) -> "LlmImputationResponsePayload":
        result_ids = [r.review_id for r in self.results]
        failed_ids = [f.review_id for f in self.failed]

        if len(result_ids) != len(set(result_ids)):
            raise ValueError("review_ids duplicados en la lista de resultados exitosos")

        if len(failed_ids) != len(set(failed_ids)):
            raise ValueError("review_ids duplicados en la lista de fallos")

        overlap = set(result_ids).intersection(set(failed_ids))
        if overlap:
            raise ValueError(f"review_ids presentes en ambas listas (éxito y fallo): {overlap}")

        return self


class LlmImputationResponse(BaseMessage):
    """Mensaje de respuesta publicado en 'llm.responses' por llm-service."""

    source: str = "llm-service"
    event_type: str = "llm.imputation.response"
    payload: LlmImputationResponsePayload


class LlmBatchError(BaseModel):
    """Detalle de un fallo global que impide procesar el lote completo."""

    code: str = Field(
        description="Código de error de fallo de lote (ej. UNAVAILABLE)",
    )
    detail: str = Field(description="Descripción técnica legible del fallo")
    retryable: bool = Field(
        default=False,
        description="Indica si el lote puede reintentarse",
    )


class LlmBatchErrorResponse(BaseModel):
    """Respuesta emitida cuando el lote completo de imputación falla."""

    batch_id: str
    success: bool = False
    error: LlmBatchError
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
