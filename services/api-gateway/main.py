import os
from typing import Any
from fastapi import FastAPI, Response, status
import httpx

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


async def check_domain_services() -> dict[str, str]:
    results = {}
    async with httpx.AsyncClient(timeout=3.0) as client:
        for name, url in DOMAIN_SERVICES.items():
            try:
                resp = await client.get(f"{url}/health")
                if resp.status_code == 200:
                    results[name] = "healthy"
                else:
                    results[name] = f"unhealthy (status {resp.status_code})"
            except Exception as e:
                logger.warning(f"Error al verificar servicio de dominio {name} ({url}): {e}")
                results[name] = "unreachable"
    return results


@app.get("/health", response_model=HealthCheckResponse)
async def health(response: Response) -> HealthCheckResponse:
    services_status = await check_domain_services()
    all_healthy = all(s == "healthy" for s in services_status.values())

    current_status = HealthStatus.HEALTHY if all_healthy else HealthStatus.UNHEALTHY
    if not all_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "domain_services": services_status,
        },
    )


@app.get("/api/status")
async def get_system_status() -> dict[str, Any]:
    services_status = await check_domain_services()
    all_healthy = all(s == "healthy" for s in services_status.values())

    return {
        "phase": "ready" if all_healthy else "degraded",
        "progress": 100 if all_healthy else 80,
        "recommender_ready": services_status.get("recommender") == "healthy",
        "services": services_status,
        "gateway": "healthy",
    }


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
