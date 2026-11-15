from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class HealthStatus(str, Enum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    DEGRADED = "degraded"


class HealthCheckResponse(BaseModel):
    service: str
    status: HealthStatus = HealthStatus.HEALTHY
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )


def create_health_response(
    service: str,
    status: HealthStatus | str = HealthStatus.HEALTHY,
    details: dict[str, Any] | None = None,
) -> HealthCheckResponse:
    """Helper para construir una respuesta estandarizada de /health."""
    if isinstance(status, str):
        status = HealthStatus(status.lower())

    return HealthCheckResponse(
        service=service,
        status=status,
        details=details or {},
    )
