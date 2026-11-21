from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, Field


class SystemPhase(StrEnum):
    """Fases canónicas del ciclo de vida del sistema (§4.A, §7.6)."""

    CLEANING = "cleaning"
    INDEXING = "indexing"
    READY = "ready"


# Mapeo canónico de las 7 claves de progreso de cleaning-agent a porcentaje
PROGRESS_MILESTONES: dict[str, int] = {
    "1_normalization": 10,
    "2_deduplication": 25,
    "3_orphan_reviews": 40,
    "4_trash_reviews": 55,
    "5_vote_collisions": 70,
    "6_semantic_imputation": 85,
    "7_completed": 100,
}


class SystemState(BaseModel):
    """Estado global del sistema consolidado para diagnóstico y frontend."""

    phase: SystemPhase = Field(
        default=SystemPhase.CLEANING,
        description="Fase actual del ciclo de vida ('cleaning', 'indexing', 'ready')",
    )
    progress: int = Field(
        default=0,
        ge=0,
        le=100,
        description="Porcentaje de avance estimado del saneamiento (0 a 100)",
    )
    curation_completed: bool = Field(
        default=False,
        description="Indica si la etapa de curación de datos ha finalizado",
    )
    recommender_ready: bool = Field(
        default=False,
        description="Indica si el modelo/servicio de recomendaciones está listo",
    )
    detail: str = Field(
        default="",
        description="Mensaje legible en español del estado o hito actual",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="Marca temporal en UTC de la última actualización de estado",
    )
