import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from enum import Enum
from typing import Annotated, Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request, Response, status
from fastapi.responses import JSONResponse
from flix_common.contracts.chat import (
    ROUTE_API_CHAT,
    ROUTE_CHAT,
    ChatErrorCode,
    ChatErrorResponse,
    ChatRequest,
    ChatResponse,
)
from flix_common.contracts.data_reader import MediaType
from flix_common.contracts.recommender import RecommendationItem
from flix_common.contracts.state import SystemPhase
from flix_common.contracts.translation import (
    ROUTE_API_TRANSLATE,
    ROUTE_TRANSLATE,
    TranslateRequest,
    TranslateResponse,
    TranslationErrorCode,
    TranslationErrorResponse,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret_optional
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


class ServiceHealthEnum(str, Enum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    UNREACHABLE = "unreachable"


_cached_llm_details: dict[str, Any] | None = None


class SystemStatusResponse(BaseModel):
    phase: SystemPhase = Field(description="Fase del sistema según arranque en frío")
    progress: int = Field(ge=0, le=100, description="Progreso porcentual (0-100)")
    recommender_ready: bool
    detail: str | None = None
    llm_details: dict[str, Any] | None = None
    services: dict[str, ServiceHealthEnum]
    gateway: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


async def check_domain_services(client: httpx.AsyncClient) -> dict[str, ServiceHealthEnum]:
    global _cache_timestamp, _cached_services, _cached_llm_details
    now = time.time()
    if now - _cache_timestamp < CACHE_TTL_SECONDS and _cached_services:
        return _cached_services

    results: dict[str, ServiceHealthEnum] = {}
    llm_details: dict[str, Any] | None = None
    for name, url in DOMAIN_SERVICES.items():
        try:
            resp = await client.get(f"{url}/health", timeout=2.0)
            if resp.status_code == 200:
                results[name] = ServiceHealthEnum.HEALTHY
                if name == "llm":
                    body = resp.json()
                    raw_details = body.get("details") if isinstance(body, dict) else None
                    if isinstance(raw_details, dict):
                        llm_details = {
                            k: raw_details[k]
                            for k in (
                                "provider",
                                "model",
                                "model_ready",
                                "model_stage",
                                "download_progress",
                                "model_error",
                            )
                            if k in raw_details
                        }
            else:
                results[name] = ServiceHealthEnum.UNHEALTHY
        except (httpx.TimeoutException, httpx.RequestError, OSError) as e:
            logger.warning(f"Servicio {name} inalcanzable ({url}): {e}")
            results[name] = ServiceHealthEnum.UNREACHABLE

    _cached_services = results
    _cached_llm_details = llm_details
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

    phase = SystemPhase.CLEANING
    progress = 0
    recommender_ready = False
    detail = None

    try:
        resp = await client.get(f"{CATALOG_URL}/status", timeout=2.0)
        if resp.status_code == 200:
            catalog_status = resp.json()
            phase = SystemPhase(catalog_status.get("phase", SystemPhase.CLEANING.value))
            progress = int(catalog_status.get("progress", 0))
            recommender_ready = bool(catalog_status.get("recommender_ready", False))
            detail = catalog_status.get("detail")
        else:
            logger.warning(f"catalog-service /status devolvió código HTTP {resp.status_code}")
    except (httpx.TimeoutException, httpx.RequestError, OSError) as e:
        logger.warning(f"Fallo al consultar /status en catalog-service: {e}")

    return SystemStatusResponse(
        phase=phase,
        progress=progress,
        recommender_ready=recommender_ready,
        detail=detail,
        llm_details=_cached_llm_details,
        services=services_status,
        gateway="healthy" if all_healthy else "degraded",
        timestamp=datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# Proxy de auditoría (/api/audit/summary, /api/audit/details)
# ---------------------------------------------------------------------------


@app.get("/api/audit/summary")
async def get_audit_summary(client: HttpClientDep) -> Response:
    return await forward_catalog_request(client, "/audit/summary")


@app.get("/api/audit/details")
async def get_audit_details(
    client: HttpClientDep,
    anomaly_type: str | None = Query(default=None, description="Filtrar por tipo de anomalía"),
    entity_type: str | None = Query(default=None, description="Filtrar por tipo de entidad"),
    after: str | None = Query(default=None, description="Cursor de paginación basada en id"),
    limit: int = Query(default=50, ge=1, le=100, description="Cantidad de registros por página"),
) -> Response:
    params: dict[str, Any] = {"limit": limit}
    if anomaly_type is not None:
        params["anomaly_type"] = anomaly_type
    if entity_type is not None:
        params["entity_type"] = entity_type
    if after is not None:
        params["after"] = after

    return await forward_catalog_request(client, "/audit/details", params=params)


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
    media_type: MediaType | None = Query(
        default=None,
        description="Filtrar por tipo de contenido (movie o series)",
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
    if media_type is not None:
        params["media_type"] = media_type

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


# ---------------------------------------------------------------------------
# Proxy de usuarios e interacciones (/api/users*, /api/interactions) (§7.3, §7.4)
# ---------------------------------------------------------------------------
async def forward_user_request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    params: dict[str, Any] | None = None,
    json_body: Any = None,
) -> Response:
    """Reenvía peticiones HTTP de forma segura hacia user-service."""
    url = f"{USER_URL.rstrip('/')}{path}"
    try:
        resp = await client.request(method, url, params=params, json=json_body)
        return Response(
            content=resp.content,
            status_code=resp.status_code,
            media_type=resp.headers.get("content-type", "application/json"),
        )
    except httpx.TimeoutException:
        logger.error(f"Timeout al comunicarse con user-service en {url}")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tiempo de espera agotado al consultar user-service",
        )
    except (httpx.RequestError, OSError) as e:
        logger.error(f"Fallo de conexión hacia user-service ({url}): {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Fallo de conexión hacia user-service: {e}",
        )


@app.get("/api/users")
async def get_users(
    client: HttpClientDep,
    q: str | None = Query(default=None, description="Búsqueda por prefijo de user_id o nombre"),
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(default=50, ge=1, le=500, description="Tamaño de página"),
) -> Response:
    params: dict[str, Any] = {"page": page, "page_size": page_size}
    if q is not None:
        params["q"] = q
    return await forward_user_request(client, "GET", "/users", params=params)


@app.get("/api/users/{user_id}")
async def get_user_by_id(user_id: str, client: HttpClientDep) -> Response:
    return await forward_user_request(client, "GET", f"/users/{user_id}")


@app.get("/api/users/{user_id}/reviews")
async def get_user_reviews(
    user_id: str,
    client: HttpClientDep,
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(default=50, ge=1, le=500, description="Tamaño de página"),
) -> Response:
    params: dict[str, Any] = {"page": page, "page_size": page_size}
    return await forward_user_request(
        client, "GET", f"/users/{user_id}/reviews", params=params
    )


@app.post("/api/interactions")
async def create_interaction(
    interaction_data: dict[str, Any],
    client: HttpClientDep,
) -> Response:
    return await forward_user_request(
        client, "POST", "/interactions", json_body=interaction_data
    )


# ---------------------------------------------------------------------------
# Rutas hacia recommender-service (E5 §6.2, Commits 7 y 9)
# ---------------------------------------------------------------------------
RECOMMENDER_TIMEOUT = 3.0  # §6.2 latencia objetivo < 100ms, timeout corto


async def forward_recommender_request(
    client: httpx.AsyncClient,
    path: str,
    params: dict[str, Any] | None = None,
) -> list[RecommendationItem]:
    """Reenvía peticiones de consulta hacia recommender-service."""
    url = f"{RECOMMENDER_URL.rstrip('/')}{path}"
    try:
        resp = await client.get(url, params=params, timeout=RECOMMENDER_TIMEOUT)
    except httpx.TimeoutException:
        logger.error(f"Timeout al comunicarse con recommender-service en {url}")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tiempo de espera agotado al consultar recommender-service",
        )
    except (httpx.RequestError, OSError) as e:
        logger.error(f"Fallo de conexión hacia recommender-service ({url}): {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Fallo de conexión hacia recommender-service: {e}",
        )

    # Traducción del 503 del recomendador a un código estable para el frontend
    if resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "RECOMMENDER_NOT_READY",
                "message": "El servicio de recomendaciones aún no está listo.",
            },
        )

    if resp.status_code == status.HTTP_404_NOT_FOUND:
        err_detail = "Recurso no encontrado en recommender-service"
        try:
            err_detail = resp.json().get("detail", err_detail)
        except Exception:
            pass
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=err_detail)

    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(
            status_code=resp.status_code,
            detail=f"Error en recommender-service: {resp.text}",
        )

    try:
        data = resp.json()
        return [RecommendationItem.model_validate(item) for item in data]
    except Exception as e:
        logger.error(f"Error parseando respuesta de recommender-service: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Respuesta inválida desde recommender-service: {e}",
        )


@app.get(
    "/api/users/{user_id}/recommendations",
    response_model=list[RecommendationItem],
)
async def get_user_recommendations(
    user_id: Annotated[
        str,
        Path(
            min_length=1,
            max_length=64,
            pattern=r"^[a-zA-Z0-9_\-]+$",
            description="Identificador del usuario",
        ),
    ],
    client: HttpClientDep,
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Cantidad máxima de recomendaciones a devolver",
    ),
) -> list[RecommendationItem]:
    params = {"limit": limit}
    return await forward_recommender_request(
        client, f"/users/{user_id}/recommendations", params=params
    )


@app.get(
    "/api/movies/{movie_id}/similar",
    response_model=list[RecommendationItem],
)
async def get_similar_movies(
    movie_id: Annotated[
        str,
        Path(
            min_length=1,
            max_length=64,
            pattern=r"^[a-zA-Z0-9_\-]+$",
            description="Identificador de la película",
        ),
    ],
    client: HttpClientDep,
    limit: int = Query(
        default=10,
        ge=1,
        le=30,
        description="Cantidad máxima de películas similares a devolver",
    ),
) -> list[RecommendationItem]:
    params = {"limit": limit}
    return await forward_recommender_request(
        client, f"/movies/{movie_id}/similar", params=params
    )


TRANSLATE_TIMEOUT = 30.0
_llm_service_token: str | None = None


def get_llm_service_token() -> str | None:
    global _llm_service_token
    if _llm_service_token is None:
        _llm_service_token = load_secret_optional("llm_service_token")
    return _llm_service_token


@app.post(
    ROUTE_API_TRANSLATE,
    response_model=TranslateResponse,
    responses={
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": TranslationErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": TranslationErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": TranslationErrorResponse},
        status.HTTP_504_GATEWAY_TIMEOUT: {"model": TranslationErrorResponse},
    },
)
async def translate(
    payload: TranslateRequest,
    raw_request: Request,
    client: HttpClientDep,
) -> Any:
    """Proxy para traducción de textos delegada a llm-service."""
    url = f"{LLM_URL.rstrip('/')}{ROUTE_TRANSLATE}"
    request_id = raw_request.headers.get("x-request-id") or uuid.uuid4().hex
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "X-Request-ID": request_id,
    }
    token = get_llm_service_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = await client.post(
            url,
            json=payload.model_dump(),
            headers=headers,
            timeout=TRANSLATE_TIMEOUT,
        )
    except httpx.TimeoutException:
        logger.error(f"Timeout al comunicarse con llm-service en {url}")
        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content=TranslationErrorResponse(
                error=TranslationErrorCode.PROVIDER_UNAVAILABLE,
                detail="Tiempo de espera agotado al consultar servicio de traducción",
            ).model_dump(),
        )
    except (httpx.RequestError, OSError) as e:
        logger.error(f"Fallo de conexión hacia llm-service ({url}): {e}")
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content=TranslationErrorResponse(
                error=TranslationErrorCode.PROVIDER_UNAVAILABLE,
                detail=f"Fallo de conexión hacia el servicio de traducción: {e}",
            ).model_dump(),
        )

    if resp.status_code == status.HTTP_200_OK:
        try:
            return TranslateResponse.model_validate(resp.json())
        except Exception as e:
            logger.error(f"Error parseando respuesta de llm-service: {e}")
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content=TranslationErrorResponse(
                    error=TranslationErrorCode.INVALID_OUTPUT,
                    detail="Respuesta inválida desde llm-service",
                ).model_dump(),
            )

    resp_headers: dict[str, str] = {}
    if "retry-after" in resp.headers:
        resp_headers["Retry-After"] = resp.headers["retry-after"]

    r_after: int | None = None
    if "retry-after" in resp.headers:
        try:
            r_after = int(resp.headers["retry-after"])
        except ValueError:
            r_after = None

    try:
        err_json = resp.json()
        if isinstance(err_json, dict):
            if "error" in err_json:
                err_content = {
                    "error": str(err_json["error"]),
                    "detail": str(err_json.get("detail", "Error en traducción")),
                    "retry_after": err_json.get("retry_after", r_after),
                }
            elif "detail" in err_json and isinstance(err_json["detail"], dict):
                inner = err_json["detail"]
                err_content = {
                    "error": str(
                        inner.get("error", TranslationErrorCode.PROVIDER_UNAVAILABLE.value)
                    ),
                    "detail": str(inner.get("detail", "Error en traducción")),
                    "retry_after": r_after,
                }
            elif "detail" in err_json:
                err_code = (
                    TranslationErrorCode.PROVIDER_RATE_LIMITED.value
                    if resp.status_code == status.HTTP_429_TOO_MANY_REQUESTS
                    else TranslationErrorCode.PROVIDER_UNAVAILABLE.value
                )
                err_content = {
                    "error": err_code,
                    "detail": str(err_json["detail"]),
                    "retry_after": r_after,
                }
            else:
                err_content = {
                    "error": TranslationErrorCode.PROVIDER_UNAVAILABLE.value,
                    "detail": str(err_json),
                    "retry_after": r_after,
                }
        else:
            err_content = {
                "error": TranslationErrorCode.PROVIDER_UNAVAILABLE.value,
                "detail": resp.text,
                "retry_after": r_after,
            }
    except Exception:
        err_content = {
            "error": TranslationErrorCode.PROVIDER_UNAVAILABLE.value,
            "detail": resp.text,
            "retry_after": r_after,
        }

    return JSONResponse(
        status_code=resp.status_code,
        content=err_content,
        headers=resp_headers or None,
    )


CHAT_TIMEOUT = 60.0


@app.post(
    ROUTE_API_CHAT,
    response_model=ChatResponse,
    responses={
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ChatErrorResponse},
        status.HTTP_502_BAD_GATEWAY: {"model": ChatErrorResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ChatErrorResponse},
        status.HTTP_504_GATEWAY_TIMEOUT: {"model": ChatErrorResponse},
    },
)
async def chat(
    payload: ChatRequest,
    raw_request: Request,
    client: HttpClientDep,
) -> Any:
    """Proxy para el asistente conversacional cinéfilo delegado a llm-service."""
    url = f"{LLM_URL.rstrip('/')}{ROUTE_CHAT}"
    request_id = raw_request.headers.get("x-request-id") or uuid.uuid4().hex
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "X-Request-ID": request_id,
    }
    token = get_llm_service_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        resp = await client.post(
            url,
            json=payload.model_dump(),
            headers=headers,
            timeout=CHAT_TIMEOUT,
        )
    except httpx.TimeoutException:
        logger.error(f"Timeout al comunicarse con llm-service en {url}")
        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content=ChatErrorResponse(
                error=ChatErrorCode.PROVIDER_TIMEOUT,
                detail="Tiempo de espera agotado al consultar el asistente conversacional",
                retryable=True,
            ).model_dump(),
        )
    except (httpx.RequestError, OSError) as e:
        logger.error(f"Fallo de conexión hacia llm-service ({url}): {e}")
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content=ChatErrorResponse(
                error=ChatErrorCode.PROVIDER_UNAVAILABLE,
                detail=f"Fallo de conexión hacia el asistente conversacional: {e}",
                retryable=True,
            ).model_dump(),
        )

    if resp.status_code == status.HTTP_200_OK:
        try:
            return ChatResponse.model_validate(resp.json())
        except Exception as e:
            logger.error(f"Error parseando respuesta de llm-service: {e}")
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content=ChatErrorResponse(
                    error=ChatErrorCode.INVALID_OUTPUT,
                    detail="Respuesta inválida desde llm-service",
                    retryable=False,
                ).model_dump(),
            )

    resp_headers: dict[str, str] = {}
    if "retry-after" in resp.headers:
        resp_headers["Retry-After"] = resp.headers["retry-after"]

    try:
        err_json = resp.json()
        if isinstance(err_json, dict):
            if "error" in err_json:
                err_content = {
                    "error": str(err_json["error"]),
                    "detail": str(err_json.get("detail", "Error en el asistente")),
                    "retryable": bool(err_json.get("retryable", False)),
                }
            elif "detail" in err_json and isinstance(err_json["detail"], dict):
                inner = err_json["detail"]
                err_content = {
                    "error": str(
                        inner.get("error", ChatErrorCode.PROVIDER_UNAVAILABLE.value)
                    ),
                    "detail": str(inner.get("detail", "Error en el asistente")),
                    "retryable": bool(inner.get("retryable", False)),
                }
            elif "detail" in err_json:
                err_code = (
                    ChatErrorCode.PROVIDER_RATE_LIMITED.value
                    if resp.status_code == status.HTTP_429_TOO_MANY_REQUESTS
                    else ChatErrorCode.PROVIDER_UNAVAILABLE.value
                )
                err_content = {
                    "error": err_code,
                    "detail": str(err_json["detail"]),
                    "retryable": resp.status_code in (429, 503, 504),
                }
            else:
                err_content = {
                    "error": ChatErrorCode.PROVIDER_UNAVAILABLE.value,
                    "detail": str(err_json),
                    "retryable": False,
                }
        else:
            err_content = {
                "error": ChatErrorCode.PROVIDER_UNAVAILABLE.value,
                "detail": resp.text,
                "retryable": False,
            }
    except Exception:
        err_content = {
            "error": ChatErrorCode.PROVIDER_UNAVAILABLE.value,
            "detail": resp.text,
            "retryable": False,
        }

    return JSONResponse(
        status_code=resp.status_code,
        content=err_content,
        headers=resp_headers or None,
    )


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
