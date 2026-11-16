import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

# Exchanges
EXCHANGE_SYSTEM_EVENTS = "system.events"

# Colas estándar del esqueleto
QUEUE_RAW_DATA = "raw-data"
QUEUE_CLEANED_DATA = "cleaned-data"
QUEUE_RECOMMENDATIONS = "recommendations"
QUEUE_CATALOG_UPDATES = "catalog-updates"

# Routing keys estándar del esqueleto
ROUTING_KEY_RAW_DATA = "data.raw"
ROUTING_KEY_CLEANED_DATA = "data.cleaned"
ROUTING_KEY_RECOMMENDATIONS = "data.recommendations"
ROUTING_KEY_CATALOG_UPDATES = "data.catalog"

# Colas RPC de la capa de datos
QUEUE_DATA_READ_REQUESTS = "data.read.requests"
QUEUE_DATA_READ_RESPONSES = "data.read.responses"
QUEUE_DATA_WRITE_REQUESTS = "data.write.requests"
QUEUE_DATA_WRITE_RESPONSES = "data.write.responses"

# Colas del canal de imputación LLM (D5)
QUEUE_LLM_REQUESTS = "llm.requests"
QUEUE_LLM_RESPONSES = "llm.responses"

# Colas de interacciones
QUEUE_INTERACTIONS = "interactions"
QUEUE_INTERACTIONS_DLQ = "interactions.dlq"

# Routing keys de eventos del ciclo de vida sobre system.events
RK_CLEANING_PROGRESS = "lifecycle.cleaning.progress"
RK_CLEANING_DONE = "lifecycle.cleaning.done"
RK_DATA_READY = "lifecycle.data.ready"
RK_RECOMMENDER_READY = "lifecycle.recommender.ready"
RK_REVIEW_PERSISTED = "lifecycle.review.persisted"

# Colas de eventos del ciclo de vida
QUEUE_LIFECYCLE_CATALOG = "lifecycle.catalog"
QUEUE_LIFECYCLE_RECOMMENDER = "lifecycle.recommender"


class BaseMessage(BaseModel):
    """Modelo base para todos los mensajes intercambiados a través del broker."""

    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    source: str
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
