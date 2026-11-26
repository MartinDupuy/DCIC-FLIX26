import asyncio
import json
import os
import re
import threading
import time
import urllib.parse
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any
from urllib.error import URLError
from urllib.request import Request, urlopen

import aio_pika
from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from flix_common.client import DataReaderClient, DataReaderClientError
from flix_common.contracts.data_reader import OffsetPage, PaginationParams
from flix_common.contracts.interaction import (
    InteractionRequest,
    UserInteraction,
    UserInteractionPayload,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.messaging import (
    EXCHANGE_INTERACTIONS,
    ROUTING_KEY_INTERACTIONS,
)
from flix_common.rabbitmq import check_rabbitmq_health
from flix_common.secrets import load_secret, load_secret_optional
from pydantic import BaseModel, ConfigDict

SERVICE_NAME = "user-service"
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "user_service")
RABBIT_SECRET_NAME = "user_service_password"
READER_TOKEN_NAME = "user_service_token"

logger = setup_logger(SERVICE_NAME)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
DATA_READER_URL = os.getenv("DATA_READER_URL", "http://data-reader:8000")
CATALOG_SERVICE_URL = os.getenv("CATALOG_SERVICE_URL", "http://catalog-service:8000")
READER_TIMEOUT = float(os.getenv("READER_TIMEOUT", "5.0"))

USERS_CACHE_TTL = 60.0
STATUS_CACHE_TTL = 3.0

# Caché en memoria para usuarios
_users_cache: list["UserPublic"] | None = None
_users_cache_time: float = 0.0
_users_lock = threading.Lock()

# Caché corta para estado vivo del sistema (§4.A, §7.6)
_status_cache: dict[str, Any] | None = None
_status_cache_time: float = 0.0
_status_lock = threading.Lock()

# Patrones de comentarios basura alineados con E2b (§7.4 y E4-P6)
TRASH_PATTERNS = {
    "n/a",
    "na",
    "-",
    "--",
    "---",
    "asdf",
    "prueba",
    "no comment",
    "sin comentario",
    "no hay comentario",
    "ok",
    "nice",
    "good",
    "idk",
    "movie",
    "1234",
}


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
    movie_title: str | None = None
    interaction_id: str | None = None


class InteractionAcceptedResponse(BaseModel):
    """Respuesta HTTP 202 Accepted tras recepción y encolado de interacción."""

    status: str = "accepted"
    interaction_id: str
    message: str = "Interacción recibida y encolada para persistencia"


# ---------------------------------------------------------------------------
# Publicador RabbitMQ con Publisher Confirms (E4-P10)
# ---------------------------------------------------------------------------
def get_rabbitmq_url() -> str:
    """Construye la URL AMQP leyendo la contraseña de secretos o entorno."""
    password = (
        load_secret_optional(RABBIT_SECRET_NAME) or os.getenv("RABBITMQ_PASS") or "guest"
    )
    enc_user = urllib.parse.quote_plus(RABBITMQ_USER)
    enc_pass = urllib.parse.quote_plus(password)
    return f"amqp://{enc_user}:{enc_pass}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"


class InteractionPublisher:
    """Publicador asíncrono sobre 'interactions' con publisher confirms y mensajes persistentes."""

    def __init__(self, amqp_url: str | None = None) -> None:
        self.amqp_url = amqp_url or get_rabbitmq_url()
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        """Establece conexión robusta, canal con confirms y exchange."""
        self.connection = await aio_pika.connect_robust(self.amqp_url)
        self.channel = await self.connection.channel(publisher_confirms=True)
        self.exchange = await self.channel.get_exchange(EXCHANGE_INTERACTIONS, ensure=False)

    async def publish_interaction(self, interaction: UserInteraction) -> None:
        """Publica el mensaje persistente y espera confirmación del broker."""
        async with self._lock:
            if self.exchange is None or self.channel is None or self.channel.is_closed:
                await self.connect()

            body = interaction.model_dump_json().encode("utf-8")
            msg = aio_pika.Message(
                body=body,
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                message_id=interaction.message_id,
            )
            assert self.exchange is not None
            await self.exchange.publish(msg, routing_key=ROUTING_KEY_INTERACTIONS)

    async def close(self) -> None:
        """Cierra ordenadamente los recursos de mensajería."""
        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()


_publisher_instance: InteractionPublisher | None = None


def get_publisher() -> InteractionPublisher:
    """Provee la instancia del publicador para inyección de dependencias."""
    global _publisher_instance
    if _publisher_instance is None:
        _publisher_instance = InteractionPublisher()
    return _publisher_instance


PublisherDep = Annotated[InteractionPublisher, Depends(get_publisher)]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield
    global _publisher_instance
    if _publisher_instance is not None:
        try:
            await _publisher_instance.close()
        except Exception as e:
            logger.warning(f"Error al cerrar publicador RabbitMQ en shutdown: {e}")


app = FastAPI(title="User-Service", version="0.1.0", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Conectividad y Dependencias HTTP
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


def get_system_phase(time_fn: Callable[[], float] = time.time) -> str:
    """Consulta /status en catalog-service con caché corta (3s); falla cerrado si no está ready."""
    global _status_cache, _status_cache_time
    now = time_fn()
    if _status_cache is None or (now - _status_cache_time) > STATUS_CACHE_TTL:
        with _status_lock:
            if _status_cache is None or (now - _status_cache_time) > STATUS_CACHE_TTL:
                url = f"{CATALOG_SERVICE_URL.rstrip('/')}/status"
                req = Request(url=url, headers={"Accept": "application/json"}, method="GET")
                try:
                    with urlopen(req, timeout=2.0) as resp:
                        data = json.loads(resp.read().decode("utf-8"))
                        _status_cache = data
                        _status_cache_time = now
                except (URLError, TimeoutError, OSError, ValueError) as e:
                    logger.error(f"Fallo al consultar /status en catalog-service ({url}): {e}")
                    raise HTTPException(
                        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                        detail="Servicio de catálogo no disponible para verificar estado",
                    ) from e

    return _status_cache.get("phase", "unknown")


def invalidate_status_cache() -> None:
    """Helper para invalidar caché de estado vivo (útil para tests)."""
    global _status_cache, _status_cache_time
    with _status_lock:
        _status_cache = None
        _status_cache_time = 0.0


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
# Validaciones de Interacción (§7.4 y E4-P6)
# ---------------------------------------------------------------------------
def validate_comment(raw_comment: str) -> str:
    """Valida comentario obligatorio, longitud (10..1000) y descarta basura."""
    cleaned = raw_comment.strip()
    if len(cleaned) < 10:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El comentario debe tener al menos 10 caracteres no vacíos",
        )
    if len(cleaned) > 1000:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El comentario no puede exceder los 1000 caracteres",
        )

    lower = cleaned.lower()
    if lower in TRASH_PATTERNS or bool(re.fullmatch(r"^[^\w\s]+$", cleaned)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="El comentario no contiene contenido semántico válido",
        )

    return cleaned


def check_user_exists(user_id: str, reader: DataReaderClient) -> bool:
    """Verifica si el usuario existe en el sistema."""
    global _users_cache
    if _users_cache is not None:
        if any(u.user_id == user_id for u in _users_cache):
            return True
    try:
        user_doc = reader.get_user_by_id(user_id)
        return bool(user_doc)
    except DataReaderClientError:
        return False


def check_movie_exists(movie_id: str, reader: DataReaderClient) -> bool:
    """Verifica si la película existe en el catálogo."""
    try:
        movie_doc = reader.get_movie_by_id(movie_id)
        return bool(movie_doc)
    except DataReaderClientError:
        return False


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

    movie_titles: dict[str, str | None] = {}
    unique_movie_ids = list({str(r.get("movie_id")) for r in raw_items if r.get("movie_id")})
    if unique_movie_ids:
        try:
            movies_batch = reader.get_movies_batch(unique_movie_ids)
            for m in movies_batch:
                mid = str(m.get("id") or m.get("_id") or "")
                raw_title = m.get("title")
                title = (
                    raw_title.strip()
                    if isinstance(raw_title, str) and raw_title.strip()
                    else None
                )
                if mid:
                    movie_titles[mid] = title
        except DataReaderClientError as e:
            logger.warning(f"Fallo al consultar títulos de películas por lote: {e}")
        except Exception as e:
            logger.warning(f"Error inesperado al consultar títulos por lote: {e}")

    items = [
        UserReviewPublic(
            id=str(r.get("id") or r.get("_id")),
            movie_id=str(r.get("movie_id")),
            movie_title=movie_titles.get(str(r.get("movie_id"))),
            user_id=str(r.get("user_id")),
            user_name=r.get("user_name"),
            rating=r.get("rating"),
            comment=r.get("comment"),
            date=r.get("date"),
            interaction_id=r.get("interaction_id"),
        )
        for r in raw_items
    ]

    return OffsetPage[UserReviewPublic](
        items=items,
        total=res.get("total", len(items)),
        page=page,
        page_size=page_size,
    )


# ---------------------------------------------------------------------------
# Endpoint de Ingesta Asincrónica de Interacciones (§7.4, E4-P2, E4-P4, E4-P6, E4-P10)
# ---------------------------------------------------------------------------
@app.post(
    "/interactions",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=InteractionAcceptedResponse,
)
async def create_interaction(
    req: InteractionRequest,
    reader: ReaderClientDep,
    publisher: PublisherDep,
) -> InteractionAcceptedResponse:
    """Valida y publica de forma confiable una interacción hacia la cola 'interactions'."""
    # 1. Verificación de fase del sistema (E4-P4): solo en 'ready'
    phase = get_system_phase()
    if phase != "ready":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"El sistema se encuentra en fase '{phase}'. "
                "Las valoraciones están pausadas hasta alcanzar la fase 'ready'."
            ),
        )

    # 2. Validación de comentario semántico obligatorio (E4-P6)
    clean_comment = validate_comment(req.comment)

    # 3. Verificación de existencia del usuario y de la película (E4-P6)
    if not check_user_exists(req.user_id, reader):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Usuario '{req.user_id}' no encontrado en el sistema",
        )

    if not check_movie_exists(req.movie_id, reader):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Película '{req.movie_id}' no encontrada en el catálogo",
        )

    # 4. Generación o propagación de idempotency_key (E4-P2)
    interaction_id = req.idempotency_key or str(uuid.uuid4())

    message = UserInteraction(
        message_id=interaction_id,
        source=SERVICE_NAME,
        event_type="interaction.created",
        payload=UserInteractionPayload(
            user_id=req.user_id,
            movie_id=req.movie_id,
            rating=req.rating,
            comment=clean_comment,
            idempotency_key=interaction_id,
        ),
    )

    # 5. Publicación persistente con confirms (E4-P10)
    try:
        await publisher.publish_interaction(message)
    except Exception as e:
        logger.error(f"Error al encolar interacción {interaction_id} en RabbitMQ: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker de mensajería no disponible para recibir la interacción",
        ) from e

    return InteractionAcceptedResponse(
        status="accepted",
        interaction_id=interaction_id,
        message="Interacción recibida y encolada para persistencia",
    )
