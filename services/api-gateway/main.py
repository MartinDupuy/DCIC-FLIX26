import os
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from pydantic import BaseModel, Field

SERVICE_NAME = "api-gateway"
logger = setup_logger(SERVICE_NAME)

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

_http_client: httpx.AsyncClient | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _http_client
    _http_client = httpx.AsyncClient(timeout=5.0)
    yield
    await _http_client.aclose()
    _http_client = None


app = FastAPI(title="API-Gateway", version="0.1.0", lifespan=lifespan)


def get_http_client() -> httpx.AsyncClient:
    """Provee el cliente HTTP asíncrono para peticiones salientes."""
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(timeout=5.0)
    return _http_client


HttpClientDep = Annotated[httpx.AsyncClient, Depends(get_http_client)]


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
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


PLACEHOLDER_SYSTEM_STATE = {
    "phase": PhaseEnum.READY,
    "progress": 100,
    "recommender_ready": True,
}


async def check_domain_services(client: httpx.AsyncClient) -> dict[str, ServiceHealthEnum]:
    global _cache_timestamp, _cached_services
    now = time.time()
    if now - _cache_timestamp < CACHE_TTL_SECONDS and _cached_services:
        return _cached_services

    results: dict[str, ServiceHealthEnum] = {}
    for name, url in DOMAIN_SERVICES.items():
        try:
            resp = await client.get(f"{url}/health", timeout=2.0)
            if resp.status_code == 200:
                results[name] = ServiceHealthEnum.HEALTHY
            else:
                results[name] = ServiceHealthEnum.UNHEALTHY
        except (httpx.TimeoutException, httpx.RequestError, OSError) as e:
            logger.warning(f"Servicio {name} inalcanzable ({url}): {e}")
            results[name] = ServiceHealthEnum.UNREACHABLE

    _cached_services = results
    _cache_timestamp = now
    return results


async def forward_catalog_request(
    client: httpx.AsyncClient,
    path: str,
    params: dict[str, Any] | None = None,
) -> Response:
    """Reenvía peticiones HTTP de forma segura hacia catalog-service."""
    url = f"{CATALOG_URL.rstrip('/')}{path}"
    try:
        resp = await client.get(url, params=params)
        return Response(
            content=resp.content,
            status_code=resp.status_code,
            media_type=resp.headers.get("content-type", "application/json"),
        )
    except httpx.TimeoutException:
        logger.error(f"Timeout al comunicarse con catalog-service en {url}")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tiempo de espera agotado al consultar catalog-service",
        )
    except (httpx.RequestError, OSError) as e:
        logger.error(f"Fallo de conexión hacia catalog-service ({url}): {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Fallo de conexión hacia catalog-service: {e}",
        )


@app.get("/health", response_model=HealthCheckResponse)
async def health(
    response: Response,
    client: HttpClientDep,
) -> HealthCheckResponse:
    services_status = await check_domain_services(client)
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
async def get_system_status(client: HttpClientDep) -> SystemStatusResponse:
    services_status = await check_domain_services(client)
    all_healthy = all(s == ServiceHealthEnum.HEALTHY for s in services_status.values())

    return SystemStatusResponse(
        phase=PLACEHOLDER_SYSTEM_STATE["phase"],
        progress=PLACEHOLDER_SYSTEM_STATE["progress"],
        recommender_ready=PLACEHOLDER_SYSTEM_STATE["recommender_ready"],
        services=services_status,
        gateway="healthy" if all_healthy else "degraded",
        timestamp=datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# Proxy de catálogo (/api/movies, /api/genres)
# ---------------------------------------------------------------------------


@app.get("/api/movies")
async def get_movies(
    client: HttpClientDep,
    genre: str | None = Query(default=None, description="Filtrar por género"),
    title_search: str | None = Query(
        default=None,
        max_length=100,
        description="Búsqueda por texto en título",
    ),
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(
        default=24,
        ge=1,
        le=48,
        description="Cantidad de películas por página (máx. 48)",
    ),
) -> Response:
    params: dict[str, Any] = {
        "page": page,
        "page_size": page_size,
    }
    if genre is not None:
        params["genre"] = genre
    if title_search is not None:
        params["title_search"] = title_search

    return await forward_catalog_request(client, "/movies", params=params)


@app.get("/api/movies/{movie_id}")
async def get_movie_detail(
    movie_id: str,
    client: HttpClientDep,
) -> Response:
    return await forward_catalog_request(client, f"/movies/{movie_id}")


@app.get("/api/movies/{movie_id}/reviews")
async def get_movie_reviews(
    movie_id: str,
    client: HttpClientDep,
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Cantidad de reseñas por página (máx. 50)",
    ),
    sort_by: Literal["date", "rating"] = Query(
        default="date",
        description="Campo de ordenamiento",
    ),
    sort_dir: Literal["asc", "desc"] = Query(
        default="desc",
        description="Dirección de ordenamiento",
    ),
) -> Response:
    params: dict[str, Any] = {
        "page": page,
        "page_size": page_size,
        "sort_by": sort_by,
        "sort_dir": sort_dir,
    }
    return await forward_catalog_request(
        client,
        f"/movies/{movie_id}/reviews",
        params=params,
    )


@app.get("/api/genres")
async def get_genres(client: HttpClientDep) -> Response:
    return await forward_catalog_request(client, "/genres")


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
