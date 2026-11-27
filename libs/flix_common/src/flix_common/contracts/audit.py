import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field

# Alias canónico para las entidades del dominio presentes en MongoDB
EntityType = Literal["movie", "review"]


class AnomalyType(StrEnum):
    """Tipos de anomalías tipadas según los requisitos de curación de §5.1 / §5.3."""

    DUPLICATE_MOVIE = "duplicate_movie"
    INVALID_YEAR = "invalid_year"
    INVALID_RUNTIME = "invalid_runtime"
    UNFORMATTED_GENRES = "unformatted_genres"
    INVALID_TITLE = "invalid_title"
    INVALID_RATING = "invalid_rating"
    MISSING_RATING = "missing_rating"
    IMPUTED_RATING = "imputed_rating"
    ORPHAN_REVIEW = "orphan_review"
    DUPLICATE_REVIEW = "duplicate_review"
    TRASH_REVIEW = "trash_review"
    INVALID_DATE = "invalid_date"
    UNRESOLVABLE_RATING = "unresolvable_rating"


class AuditEntry(BaseModel):
    """Registro de una anomalía diagnosticada y saneada por cleaning-agent."""

    entry_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    anomaly_type: AnomalyType = Field(
        description="Identificador tipado de la anomalía saneada",
    )
    entity_type: EntityType = Field(
        description="Tipo de documento afectado ('movie' o 'review')",
    )
    entity_id: str = Field(
        description="Identificador canónico del documento en MongoDB",
    )
    description: str = Field(description="Explicación legible de la acción tomada")
    before: dict[str, Any] | None = Field(
        default=None,
        description="Estado previo a la corrección (None si se descartó)",
    )
    after: dict[str, Any] | None = Field(
        default=None,
        description="Estado posterior a la corrección (None si fue purgado)",
    )
    llm_justification: str | None = Field(
        default=None,
        description="Justificación semántica del LLM si intervino en la corrección",
    )
    imputation_method: Literal["llm", "fallback"] | None = Field(
        default=None,
        description=("Método de imputación de calificación ('llm' o 'fallback')"),
    )
    llm_provider: str | None = Field(
        default=None,
        description="Proveedor LLM utilizado cuando imputation_method == 'llm'",
    )
    llm_model: str | None = Field(
        default=None,
        description="Modelo LLM utilizado cuando imputation_method == 'llm'",
    )
    run_id: str | None = Field(
        default=None,
        description="Identificador informativo de corrida o reintento de curación",
    )
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Momento exacto en que se registró la operación de auditoría",
    )


class AuditMetricGroup(BaseModel):
    """Grupo agregado resultante del cruce anomaly_type x entity_type x imputation."""

    anomaly_type: AnomalyType = Field(description="Tipo de anomalía saneada")
    entity_type: EntityType = Field(
        description="Tipo de entidad afectada ('movie' o 'review')",
    )
    imputation_method: Literal["llm", "fallback"] | None = Field(
        default=None,
        description="Método de imputación aplicado si corresponde",
    )
    count: int = Field(ge=0, description="Cantidad total de registros en este grupo")


class AuditSummaryResponse(BaseModel):
    """Resumen consolidado de auditoría para el tablero y métricas macro (§5.3)."""

    total_anomalies: int = Field(
        ge=0,
        description="Total general de anomalías detectadas y saneadas",
    )
    by_type: dict[str, int] = Field(
        default_factory=dict,
        description="Conteo agrupado por tipo de anomalía",
    )
    by_entity: dict[str, int] = Field(
        default_factory=dict,
        description="Conteo agrupado por entidad (movie/review)",
    )
    unresolvable_reviews_count: int = Field(
        default=0,
        ge=0,
        description=(
            "Cantidad de reseñas con calificación nula/ausente en reviews "
            "(pendientes de imputar durante curación, o no resueltas tras finalizar)"
        ),
    )
    breakdown: list[AuditMetricGroup] = Field(
        default_factory=list,
        description="Desglose cruzado de anomalías por tipo, entidad y método",
    )


class CurationState(BaseModel):
    """Estado persistente de la curación para warm start y diagnóstico."""

    completed: bool = False
    phase: str = "pending"
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metrics: dict[str, int] = Field(default_factory=dict)


class AuditBatchResult(BaseModel):
    """Resultado de persistencia por lote de auditoría ($setOnInsert idempotente)."""

    saved_count: int = Field(ge=0, description="Cantidad de nuevos registros insertados")
    already_present_count: int = Field(
        ge=0,
        description="Cantidad de registros existentes preservados sin modificación",
    )


# Estado de curación por defecto para arranques en frío antes del saneamiento
DEFAULT_CURATION_STATE = CurationState(
    completed=False,
    phase="cleaning",
    started_at=None,
    completed_at=None,
    metrics={},
)
