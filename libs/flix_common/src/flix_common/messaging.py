import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

# Exchanges
EXCHANGE_SYSTEM_EVENTS = "system.events"

# Colas estándar del sistema
QUEUE_RAW_DATA = "raw-data"
QUEUE_CLEANED_DATA = "cleaned-data"
QUEUE_RECOMMENDATIONS = "recommendations"
QUEUE_CATALOG_UPDATES = "catalog-updates"

# Routing keys estándar
ROUTING_KEY_RAW_DATA = "data.raw"
ROUTING_KEY_CLEANED_DATA = "data.cleaned"
ROUTING_KEY_RECOMMENDATIONS = "data.recommendations"
ROUTING_KEY_CATALOG_UPDATES = "data.catalog"


class BaseMessage(BaseModel):
    """Modelo base para todos los mensajes intercambiados a través del broker."""

    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    source: str
    event_type: str
    payload: dict[str, Any] = Field(default_factory=dict)
