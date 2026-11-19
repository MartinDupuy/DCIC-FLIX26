"""Contratos de comunicación entre microservicios de DCIC-Flix26."""

from flix_common.contracts.audit import (
    AuditEntry,
    CurationState,
    EntityType,
)
from flix_common.contracts.data_reader import (
    ROUTE_AUDIT_DETAILS,
    ROUTE_AUDIT_SUMMARY,
    ROUTE_COUNT_MOVIES,
    ROUTE_COUNT_REVIEWS,
    ROUTE_GENRES,
    ROUTE_REVIEWS_BY_MOVIE,
    ROUTE_REVIEWS_BY_USER,
    ROUTE_USER_BY_ID,
    ROUTE_USERS,
    AuditDetailsParams,
    MovieFilter,
    MoviesBatchParams,
    PaginationParams,
    ReviewsBatchParams,
)
from flix_common.contracts.data_reader import (
    ROUTE_CURATION_STATE as ROUTE_READER_CURATION_STATE,
)
from flix_common.contracts.data_reader import (
    ROUTE_MOVIE_BY_ID as ROUTE_READER_MOVIE_BY_ID,
)
from flix_common.contracts.data_reader import (
    ROUTE_MOVIES as ROUTE_READER_MOVIES,
)
from flix_common.contracts.data_reader import (
    ROUTE_MOVIES_BATCH as ROUTE_READER_MOVIES_BATCH,
)
from flix_common.contracts.data_reader import (
    ROUTE_REVIEWS as ROUTE_READER_REVIEWS,
)
from flix_common.contracts.data_reader import (
    ROUTE_REVIEWS_BATCH as ROUTE_READER_REVIEWS_BATCH,
)
from flix_common.contracts.data_writer import (
    ROUTE_AUDIT,
    ROUTE_AUDIT_BATCH,
    ROUTE_DELETE_ENTITIES,
    DeleteEntitiesParams,
    UpdateMovieFieldsParams,
    UpdateReviewFieldsParams,
)
from flix_common.contracts.data_writer import (
    ROUTE_CURATION_STATE as ROUTE_WRITER_CURATION_STATE,
)
from flix_common.contracts.data_writer import (
    ROUTE_MOVIE_BY_ID as ROUTE_WRITER_MOVIE_BY_ID,
)
from flix_common.contracts.data_writer import (
    ROUTE_MOVIES as ROUTE_WRITER_MOVIES,
)
from flix_common.contracts.data_writer import (
    ROUTE_MOVIES_BATCH as ROUTE_WRITER_MOVIES_BATCH,
)
from flix_common.contracts.data_writer import (
    ROUTE_REVIEW_BY_ID as ROUTE_WRITER_REVIEW_BY_ID,
)
from flix_common.contracts.data_writer import (
    ROUTE_REVIEWS as ROUTE_WRITER_REVIEWS,
)
from flix_common.contracts.data_writer import (
    ROUTE_REVIEWS_BATCH as ROUTE_WRITER_REVIEWS_BATCH,
)
from flix_common.contracts.interaction import (
    InteractionRequest,
    UserInteraction,
    UserInteractionPayload,
)
from flix_common.contracts.lifecycle import (
    CleaningDoneEvent,
    CleaningDonePayload,
    CleaningProgressEvent,
    CleaningProgressPayload,
    DataReadyEvent,
    DataReadyPayload,
    RecommenderReadyEvent,
    RecommenderReadyPayload,
    ReviewPersistedEvent,
    ReviewPersistedPayload,
)
from flix_common.contracts.llm import (
    IMPUTATION_MAX_BATCH_SIZE,
    IMPUTATION_MAX_JUSTIFICATION_LENGTH,
    IMPUTATION_MAX_TEXT_LENGTH,
    LLM_ERR_INTERNAL,
    LLM_ERR_TIMEOUT,
    LLM_ERR_UNAVAILABLE,
    ImputationFailure,
    ImputationFailureReason,
    ImputedRating,
    LlmBatchError,
    LlmBatchErrorResponse,
    LlmImputationRequest,
    LlmImputationRequestPayload,
    LlmImputationResponse,
    LlmImputationResponsePayload,
    ReviewForImputation,
)

__all__ = [
    # Tipos comunes y auditoría
    "EntityType",
    "AuditEntry",
    "CurationState",
    # Data reader - Rutas y Parámetros
    "ROUTE_READER_MOVIES",
    "ROUTE_READER_MOVIES_BATCH",
    "ROUTE_COUNT_MOVIES",
    "ROUTE_READER_MOVIE_BY_ID",
    "ROUTE_GENRES",
    "ROUTE_READER_REVIEWS",
    "ROUTE_READER_REVIEWS_BATCH",
    "ROUTE_COUNT_REVIEWS",
    "ROUTE_REVIEWS_BY_MOVIE",
    "ROUTE_REVIEWS_BY_USER",
    "ROUTE_USERS",
    "ROUTE_USER_BY_ID",
    "ROUTE_READER_CURATION_STATE",
    "ROUTE_AUDIT_SUMMARY",
    "ROUTE_AUDIT_DETAILS",
    "PaginationParams",
    "MovieFilter",
    "MoviesBatchParams",
    "ReviewsBatchParams",
    "AuditDetailsParams",
    # Data writer - Rutas y Parámetros
    "ROUTE_WRITER_MOVIES",
    "ROUTE_WRITER_MOVIES_BATCH",
    "ROUTE_WRITER_MOVIE_BY_ID",
    "ROUTE_WRITER_REVIEWS",
    "ROUTE_WRITER_REVIEWS_BATCH",
    "ROUTE_WRITER_REVIEW_BY_ID",
    "ROUTE_DELETE_ENTITIES",
    "ROUTE_WRITER_CURATION_STATE",
    "ROUTE_AUDIT",
    "ROUTE_AUDIT_BATCH",
    "DeleteEntitiesParams",
    "UpdateMovieFieldsParams",
    "UpdateReviewFieldsParams",
    # Interacción
    "InteractionRequest",
    "UserInteractionPayload",
    "UserInteraction",
    # Ciclo de vida
    "CleaningProgressPayload",
    "CleaningProgressEvent",
    "CleaningDonePayload",
    "CleaningDoneEvent",
    "DataReadyPayload",
    "DataReadyEvent",
    "RecommenderReadyPayload",
    "RecommenderReadyEvent",
    "ReviewPersistedPayload",
    "ReviewPersistedEvent",
    # Canal de imputación LLM
    "IMPUTATION_MAX_BATCH_SIZE",
    "IMPUTATION_MAX_TEXT_LENGTH",
    "IMPUTATION_MAX_JUSTIFICATION_LENGTH",
    "LLM_ERR_UNAVAILABLE",
    "LLM_ERR_TIMEOUT",
    "LLM_ERR_INTERNAL",
    "ImputationFailureReason",
    "ReviewForImputation",
    "ImputedRating",
    "ImputationFailure",
    "LlmBatchError",
    "LlmBatchErrorResponse",
    "LlmImputationRequestPayload",
    "LlmImputationRequest",
    "LlmImputationResponsePayload",
    "LlmImputationResponse",
]
