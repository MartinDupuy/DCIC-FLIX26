import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

# Exchanges
EXCHANGE_SYSTEM_EVENTS = "system.events"
EXCHANGE_INTERACTIONS = "interactions"
EXCHANGE_INTERACTIONS_DLX = "interactions.dlx"
EXCHANGE_LLM = "llm"

# Colas del canal de imputación LLM (D5)
QUEUE_LLM_REQUESTS = "llm.requests"
QUEUE_LLM_RESPONSES = "llm.responses"

# Colas de interacciones
QUEUE_INTERACTIONS = "interactions"
QUEUE_INTERACTIONS_RETRY = "interactions.retry"
QUEUE_INTERACTIONS_FAILED = "interactions.failed"
QUEUE_INTERACTIONS_DLQ = "interactions.failed"  # Alias retrocompatible

# Routing keys de interacciones
ROUTING_KEY_INTERACTIONS = "interactions"
ROUTING_KEY_INTERACTIONS_RETRY = "interactions.retry"
ROUTING_KEY_INTERACTIONS_FAILED = "interactions.failed"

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
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source: str
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
