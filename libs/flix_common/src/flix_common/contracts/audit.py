import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

# Alias canónico para las entidades del dominio presentes en MongoDB
EntityType = Literal["movie", "review"]


class AuditEntry(BaseModel):
    """Registro de una anomalía diagnosticada y saneada por cleaning-agent."""

    entry_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    anomaly_type: str = Field(
        description="Identificador de la anomalía (ej: duplicate_movie, corrupt_year)"
    )
    entity_type: EntityType = Field(
        description="Tipo de documento afectado ('movie' o 'review')"
    )
    entity_id: str = Field(description="Identificador del documento en MongoDB")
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
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Momento exacto en que se registró la operación de auditoría",
    )


class CurationState(BaseModel):
    """Estado persistente de la curación para warm start y diagnóstico."""

    completed: bool = False
    phase: str = "pending"
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metrics: dict[str, int] = Field(default_factory=dict)
