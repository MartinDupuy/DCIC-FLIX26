from datetime import datetime, timezone
from enum import Enum
import os
import time
from typing import Any
from fastapi import FastAPI, Response, status
import httpx
from pydantic import BaseModel, Field

from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger

SERVICE_NAME = "api-gateway"
logger = setup_logger(SERVICE_NAME)

app = FastAPI(title="API-Gateway", version="0.1.0")

CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog-service:8000")
RECOMMENDER_URL = os.getenv("RECOMMENDER_URL", "http://recommender-service:8000")
USER_URL = os.getenv("USER_URL", "http://user-service:8000")
LLM_URL = os.getenv("LLM_URL", "http://llm-service:8000")

DOMAIN_SERVICES = {
    "catalog": CATALOG_URL,
    "recommender": RECOMMENDER_URL,
    "user": USER_URL,
    "llm": LLM_URL,
}

CACHE_TTL_SECONDS = 2.0
_cache_timestamp: float = 0.0
_cached_services: dict[str, "ServiceHealthEnum"] = {}


class PhaseEnum(str, Enum):
    CLEANING = "cleaning"
    INDEXING = "indexing"
    READY = "ready"


class ServiceHealthEnum(str, Enum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    UNREACHABLE = "unreachable"


class SystemStatusResponse(BaseModel):
    phase: PhaseEnum = Field(description="Fase del sistema según arranque en frío")
    progress: int = Field(ge=0, le=100, description="Progreso porcentual (0-100)")
    recommender_ready: bool
    services: dict[str, ServiceHealthEnum]
    gateway: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# Placeholder de estado para la etapa de esqueleto (a reemplazar en fases posteriores con eventos reales)
PLACEHOLDER_SYSTEM_STATE = {
    "phase": PhaseEnum.READY,
    "progress": 100,
    "recommender_ready": True,
}


async def check_domain_services() -> dict[str, ServiceHealthEnum]:
    global _cache_timestamp, _cached_services
    now = time.time()
    if now - _cache_timestamp < CACHE_TTL_SECONDS and _cached_services:
        return _cached_services

    results: dict[str, ServiceHealthEnum] = {}
    async with httpx.AsyncClient(timeout=2.0) as client:
        for name, url in DOMAIN_SERVICES.items():
            try:
                resp = await client.get(f"{url}/health")
                if resp.status_code == 200:
                    results[name] = ServiceHealthEnum.HEALTHY
                else:
                    results[name] = ServiceHealthEnum.UNHEALTHY
            except Exception as e:
                logger.warning(f"Servicio {name} inalcanzable ({url}): {e}")
                results[name] = ServiceHealthEnum.UNREACHABLE

    _cached_services = results
    _cache_timestamp = now
    return results


@app.get("/health", response_model=HealthCheckResponse)
async def health(response: Response) -> HealthCheckResponse:
    services_status = await check_domain_services()
    all_healthy = all(s == ServiceHealthEnum.HEALTHY for s in services_status.values())

    current_status = HealthStatus.HEALTHY if all_healthy else HealthStatus.UNHEALTHY
    if not all_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "domain_services": {k: v.value for k, v in services_status.items()},
        },
    )


@app.get("/api/status", response_model=SystemStatusResponse)
async def get_system_status() -> SystemStatusResponse:
    services_status = await check_domain_services()
    all_healthy = all(s == ServiceHealthEnum.HEALTHY for s in services_status.values())

    return SystemStatusResponse(
        phase=PLACEHOLDER_SYSTEM_STATE["phase"],
        progress=PLACEHOLDER_SYSTEM_STATE["progress"],
        recommender_ready=PLACEHOLDER_SYSTEM_STATE["recommender_ready"],
        services=services_status,
        gateway="healthy" if all_healthy else "degraded",
        timestamp=datetime.now(timezone.utc),
    )


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
