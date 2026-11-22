import json
import os
import threading
import time
from collections.abc import Callable
from typing import Annotated, Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from flix_common.client import DataReaderClient, DataReaderClientError
from flix_common.contracts.data_reader import OffsetPage, PaginationParams
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.rabbitmq import check_rabbitmq_health
from flix_common.secrets import load_secret
from pydantic import BaseModel, ConfigDict

SERVICE_NAME = "user-service"
RABBITMQ_USER = "user_service"
RABBIT_SECRET_NAME = "user_service_password"
READER_TOKEN_NAME = "user_service_token"

logger = setup_logger(SERVICE_NAME)

app = FastAPI(title="User-Service", version="0.1.0")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
DATA_READER_URL = os.getenv("DATA_READER_URL", "http://data-reader:8000")
READER_TIMEOUT = float(os.getenv("READER_TIMEOUT", "5.0"))

USERS_CACHE_TTL = 60.0

# Caché en memoria para usuarios
_users_cache: list["UserPublic"] | None = None
_users_cache_time: float = 0.0
_users_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Modelos Públicos (§7.3 Selector de Usuario y Privacidad de Emails)
# ---------------------------------------------------------------------------
class UserPublic(BaseModel):
    """Proyección pública de usuario para selector de identidad (sin email por §7.3)."""

    model_config = ConfigDict(extra="ignore")

    user_id: str
    user_name: str | None = None
    reviews_count: int = 0


class UserReviewPublic(BaseModel):
    """Proyección pública de reseña en historial de usuario (sin email)."""

    model_config = ConfigDict(extra="ignore")

    id: str
    movie_id: str
    user_id: str
    user_name: str | None = None
    rating: float | int | None = None
    comment: str | None = None
    date: Any = None


# ---------------------------------------------------------------------------
# Conectividad y Dependencias
# ---------------------------------------------------------------------------
def get_reader_token() -> str | None:
    """Carga el token de autenticación para consultar data-reader."""
    try:
        return load_secret(READER_TOKEN_NAME)
    except (OSError, ValueError, KeyError) as e:
        logger.warning(f"No se pudo cargar el secreto {READER_TOKEN_NAME}: {e}")
        return None


def get_reader_client() -> DataReaderClient:
    """Provee una instancia configurada de DataReaderClient para inyección de dependencias."""
    token = get_reader_token()
    return DataReaderClient(
        base_url=DATA_READER_URL,
        token=token,
        timeout=READER_TIMEOUT,
    )


ReaderClientDep = Annotated[DataReaderClient, Depends(get_reader_client)]


def handle_reader_error(e: DataReaderClientError) -> None:
    """Mapea errores de data-reader a códigos HTTP semánticos."""
    logger.error(f"Error de comunicación con data-reader: {e}")
    if e.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recurso no encontrado en data-reader",
        )

    err_str = str(e).lower()
    if "timed out" in err_str or "timeout" in err_str or e.status_code == 504:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tiempo de espera agotado al consultar data-reader",
        )

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Error al consultar data-reader: {e}",
    )


def check_rabbitmq() -> dict[str, Any]:
    """Verifica conectividad básica con RabbitMQ."""
    try:
        rabbit_pass = load_secret(RABBIT_SECRET_NAME)
    except Exception as e:
        logger.error(f"Error al obtener credenciales de RabbitMQ: {e}")
        return {"status": "disconnected", "error": str(e)}
    return check_rabbitmq_health(
        user=RABBITMQ_USER,
        password=rabbit_pass,
        host=RABBITMQ_HOST,
        port=RABBITMQ_PORT,
    )


def check_reader() -> dict[str, Any]:
    """Verifica conectividad básica con data-reader sin bloquear en caso de corte."""
    url = f"{DATA_READER_URL.rstrip('/')}/health"
    try:
        req = Request(url=url, headers={"Accept": "application/json"}, method="GET")
        with urlopen(req, timeout=1.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {
                "status": "reachable",
                "reader_status": data.get("status"),
                "url": DATA_READER_URL,
            }
    except (URLError, TimeoutError, OSError, ValueError) as e:
        logger.warning(f"No se pudo contactar a data-reader ({url}): {e}")
        return {
            "status": "unreachable",
            "url": DATA_READER_URL,
            "error": str(e),
        }


# ---------------------------------------------------------------------------
# Caché de Usuarios en Memoria
# ---------------------------------------------------------------------------
def get_cached_users(
    reader: DataReaderClient,
    time_fn: Callable[[], float] = time.time,
) -> list[UserPublic]:
    """Obtiene la lista completa de usuarios agrupados desde data-reader con caché (60s)."""
    global _users_cache, _users_cache_time
    now = time_fn()
    if _users_cache is None or (now - _users_cache_time) > USERS_CACHE_TTL:
        with _users_lock:
            if _users_cache is None or (now - _users_cache_time) > USERS_CACHE_TTL:
                users_accum: list[UserPublic] = []
                page = 1
                while True:
                    try:
                        res = reader.get_users(
                            pagination=PaginationParams(page=page, page_size=500),
                        )
                    except DataReaderClientError as e:
                        if _users_cache is not None:
                            logger.warning(
                                f"Fallo al refrescar caché: {e}. Sirviendo caché previa."
                            )
                            return _users_cache
                        handle_reader_error(e)

                    items = res.get("items", [])
                    for item in items:
                        users_accum.append(
                            UserPublic(
                                user_id=item["user_id"],
                                user_name=item.get("user_name"),
                                reviews_count=item.get("reviews_count", 0),
                            )
                        )
                    total_pages = res.get("total_pages", 1)
                    if page >= total_pages or not items:
                        break
                    page += 1

                _users_cache = users_accum
                _users_cache_time = now

    return _users_cache


def invalidate_users_cache() -> None:
    """Helper para invalidar caché de usuarios (útil para tests y recarga manual)."""
    global _users_cache, _users_cache_time
    with _users_lock:
        _users_cache = None
        _users_cache_time = 0.0


# ---------------------------------------------------------------------------
# Endpoints de Diagnóstico y Salud
# ---------------------------------------------------------------------------
@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    rabbit_status = check_rabbitmq()
    reader_status = check_reader()
    token = get_reader_token()
    token_configured = bool(token)

    is_healthy = rabbit_status.get("status") == "connected" and token_configured
    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "rabbitmq": rabbit_status,
            "data_reader": reader_status,
            "token_configured": token_configured,
        },
    )


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}


# ---------------------------------------------------------------------------
# Endpoints de Usuarios (§7.3 Selector y Perfil de Usuario)
# ---------------------------------------------------------------------------
@app.get("/users", response_model=OffsetPage[UserPublic])
def list_users(
    reader: ReaderClientDep,
    q: str | None = Query(
        default=None,
        description="Búsqueda por prefijo de user_id o subcadena en nombre",
    ),
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(default=50, ge=1, le=500, description="Tamaño de página"),
) -> OffsetPage[UserPublic]:
    """Lista usuarios paginados con filtro por prefijo/nombre y caché en memoria (sin emails)."""
    all_users = get_cached_users(reader)

    filtered = all_users
    if q:
        q_clean = q.strip().lower()
        filtered = [
            u
            for u in all_users
            if u.user_id.lower().startswith(q_clean)
            or (u.user_name and q_clean in u.user_name.lower())
        ]

    total = len(filtered)
    skip = (page - 1) * page_size
    items = filtered[skip : skip + page_size]
    return OffsetPage[UserPublic](
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@app.get("/users/{user_id}", response_model=UserPublic)
def get_user_by_id(
    user_id: str,
    reader: ReaderClientDep,
) -> UserPublic:
    """Obtiene el resumen público de un usuario específico; devuelve 404 si no existe."""
    # Verificar primero en caché si está disponible
    global _users_cache
    if _users_cache is not None:
        for u in _users_cache:
            if u.user_id == user_id:
                return u

    try:
        data = reader.get_user_by_id(user_id)
        if not data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Usuario '{user_id}' no encontrado",
            )
        return UserPublic(
            user_id=data["user_id"],
            user_name=data.get("user_name"),
            reviews_count=data.get("reviews_count", 0),
        )
    except DataReaderClientError as e:
        handle_reader_error(e)


@app.get("/users/{user_id}/reviews", response_model=OffsetPage[UserReviewPublic])
def get_user_reviews(
    user_id: str,
    reader: ReaderClientDep,
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(default=50, ge=1, le=500, description="Tamaño de página"),
) -> OffsetPage[UserReviewPublic]:
    """Obtiene el historial paginado de reseñas de un usuario (sin emails)."""
    # Validar existencia del usuario
    user_exists = False
    global _users_cache
    if _users_cache is not None:
        user_exists = any(u.user_id == user_id for u in _users_cache)

    if not user_exists:
        try:
            u_data = reader.get_user_by_id(user_id)
            if not u_data:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Usuario '{user_id}' no encontrado",
                )
        except DataReaderClientError as e:
            handle_reader_error(e)

    try:
        res = reader.get_reviews_by_user(
            user_id=user_id,
            pagination=PaginationParams(page=page, page_size=page_size),
        )
    except DataReaderClientError as e:
        handle_reader_error(e)

    raw_items = res.get("items", [])
    items = [
        UserReviewPublic(
            id=str(r.get("id") or r.get("_id")),
            movie_id=str(r.get("movie_id")),
            user_id=str(r.get("user_id")),
            user_name=r.get("user_name"),
            rating=r.get("rating"),
            comment=r.get("comment"),
            date=r.get("date"),
        )
        for r in raw_items
    ]

    return OffsetPage[UserReviewPublic](
        items=items,
        total=res.get("total", len(items)),
        page=page,
        page_size=page_size,
    )
