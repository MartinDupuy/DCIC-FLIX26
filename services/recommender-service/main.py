import asyncio
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from consumer import RecommenderLifecycleConsumer
from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from flix_common.client import DataReaderClient
from flix_common.contracts.recommender import (
    MovieCard,
    RecommendationItem,
    RecommendationReason,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.rabbitmq import check_rabbitmq_health
from flix_common.secrets import load_secret, load_secret_optional
from publisher import RecommenderEventPublisher
from state import RecommenderState, RecommenderStatus

SERVICE_NAME = "recommender-service"
RABBITMQ_USER = "recommender_service"
SECRET_NAME = "recommender_service_password"

logger = setup_logger(SERVICE_NAME)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
DATA_READER_URL = os.getenv("DATA_READER_URL", "http://data-reader:8000")

recommender_state = RecommenderState()


async def check_curation_on_startup(
    state: RecommenderState,
    client_factory: Callable[[], DataReaderClient] | None = None,
    max_attempts: int = 5,
    base_delay_s: float = 2.0,
    max_delay_s: float = 20.0,
) -> None:
    """Consulta get_curation_state con backoff acotado para warm start (§4.B)."""
    def _default_client() -> DataReaderClient:
        token = load_secret_optional("recommender_token") or os.getenv("DATA_READER_TOKEN")
        return DataReaderClient(base_url=DATA_READER_URL, token=token, timeout=5.0)

    factory = client_factory or _default_client
    for attempt in range(max_attempts):
        if state.status != RecommenderStatus.WAITING:
            return
        try:
            client = factory()
            curation_state = await asyncio.to_thread(client.get_curation_state)
            if curation_state and curation_state.get("completed") is True:
                data_version = curation_state.get("data_version") or "v1"
                logger.info(
                    "Warm start: datos saneados en data-reader. Disparando carga..."
                )
                await state.trigger_indexing(
                    trigger_source="warm_start",
                    data_version=data_version,
                )
                return
            logger.info(
                "Cold start: datos aún no saneados. Esperando señal lifecycle.data.ready..."
            )
            return
        except Exception as e:
            if attempt + 1 >= max_attempts:
                logger.warning(
                    f"No se pudo consultar estado inicial de curación en data-reader "
                    f"tras {max_attempts} intentos: {e}. Permaneciendo en 'waiting'."
                )
                return
            delay = min(base_delay_s * (2**attempt), max_delay_s)
            logger.warning(
                f"data-reader no disponible en chequeo inicial ({attempt + 1}/{max_attempts}): "
                f"{e}. Reintentando en {delay:.1f}s..."
            )
            await asyncio.sleep(delay)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info(f"Iniciando {SERVICE_NAME}...")

    # 1. Iniciar publicador de eventos RabbitMQ
    publisher = RecommenderEventPublisher()
    recommender_state.publisher = publisher
    app.state.publisher = publisher

    # 2. Iniciar consumidor de ciclo de vida en segundo plano
    consumer = RecommenderLifecycleConsumer(state=recommender_state)
    consumer_task = asyncio.create_task(consumer.run())
    app.state.consumer = consumer
    app.state.consumer_task = consumer_task

    # 3. Verificar estado de curación para Warm Start (§4.B)
    startup_check_task = asyncio.create_task(check_curation_on_startup(recommender_state))
    recovery_task = asyncio.create_task(recommender_state.supervise_recovery())

    try:
        yield
    finally:
        logger.info(f"Apagando {SERVICE_NAME}...")
        recommender_state.stop_recovery()
        for bg_task in (startup_check_task, recovery_task):
            if not bg_task.done():
                bg_task.cancel()
                await asyncio.gather(bg_task, return_exceptions=True)
        consumer.stop()
        if not consumer_task.done():
            consumer_task.cancel()
            await asyncio.gather(consumer_task, return_exceptions=True)
        await consumer.close()
        await publisher.close()
        logger.info(f"{SERVICE_NAME} finalizado ordenadamente.")


app = FastAPI(title="Recommender-Service", version="0.1.0", lifespan=lifespan)
app.state.recommender_state = recommender_state


def check_rabbitmq() -> dict[str, Any]:
    try:
        rabbit_pass = load_secret(SECRET_NAME)
    except Exception as e:
        logger.error(f"Error al obtener credenciales de RabbitMQ: {e}")
        return {"status": "disconnected", "error": str(e)}
    return check_rabbitmq_health(
        user=RABBITMQ_USER,
        password=rabbit_pass,
        host=RABBITMQ_HOST,
        port=RABBITMQ_PORT,
    )


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    rabbit_status = check_rabbitmq()

    is_healthy = rabbit_status.get("status") == "connected"
    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    state: RecommenderState = getattr(app.state, "recommender_state", recommender_state)

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "status": state.status.value,
            "movies_count": state.movies_count,
            "reviews_count": state.reviews_count,
            "vocab_size": state.content_index.vocab_size if state.content_index else 0,
            "recovery_attempts": state.recovery_attempts,
            "last_error": state.last_error,
            "rabbitmq": rabbit_status,
        },
    )


@app.get("/users/{user_id}/recommendations", response_model=list[RecommendationItem])
def get_user_recommendations(
    user_id: str,
    request: Request,
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Cantidad máxima de recomendaciones a devolver",
    ),
) -> list[RecommendationItem]:
    """Retorna las recomendaciones para un usuario o fallback popular en cold start."""
    state: RecommenderState = getattr(
        request.app.state, "recommender_state", recommender_state
    )

    if state.status != RecommenderStatus.READY or state.user_recommender_index is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="recommender_not_ready",
        )

    enriched_items = state.user_recommender_index.get_recommendations_enriched(
        user_id=user_id,
        limit=limit,
    )
    if enriched_items is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Usuario '{user_id}' no encontrado",
        )

    response_items: list[RecommendationItem] = []
    for item in enriched_items:
        m = item["movie"]
        card = MovieCard(
            id=m.id,
            title=m.title,
            year=m.year,
            genres=m.genres,
            poster=m.poster,
            imdb_rating=m.imdb_rating,
        )
        r_dict = item.get("reason", {})
        reason = RecommendationReason(
            strategy=item["strategy"],
            source_movie_id=r_dict.get("source_movie_id"),
            source_movie_title=r_dict.get("source_movie_title"),
            shared_genres=r_dict.get("shared_genres", []),
            shared_directors=r_dict.get("shared_directors", []),
            shared_cast=r_dict.get("shared_cast", []),
        )
        response_items.append(
            RecommendationItem(
                movie=card,
                score=item["score"],
                strategy=item["strategy"],
                reason=reason,
            )
        )

    return response_items


@app.get("/movies/{movie_id}/similar", response_model=list[RecommendationItem])
def get_similar_movies(
    movie_id: str,
    request: Request,
    limit: int = Query(
        default=10,
        ge=1,
        le=30,
        description="Cantidad máxima de películas similares a devolver",
    ),
) -> list[RecommendationItem]:
    """Retorna las películas más afines precomputadas o lista vacía si no tiene vecinas."""
    state: RecommenderState = getattr(
        request.app.state, "recommender_state", recommender_state
    )

    if (
        state.status != RecommenderStatus.READY
        or state.content_index is None
        or state.neighbors_index is None
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="recommender_not_ready",
        )

    source_movie = state.content_index.get_movie(movie_id)
    if source_movie is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Película '{movie_id}' no encontrada",
        )

    similar_items = state.neighbors_index.get_similar_movies(
        movie_id=movie_id,
        limit=limit,
    )

    response_items: list[RecommendationItem] = []
    for item in similar_items:
        m = item["movie"]
        card = MovieCard(
            id=m.id,
            title=m.title,
            year=m.year,
            genres=m.genres,
            poster=m.poster,
            imdb_rating=m.imdb_rating,
        )
        r_dict = item.get("reason", {})
        reason = RecommendationReason(
            strategy=item.get("strategy", "content"),
            source_movie_id=r_dict.get("source_movie_id"),
            source_movie_title=r_dict.get("source_movie_title"),
            shared_genres=r_dict.get("shared_genres", []),
            shared_directors=r_dict.get("shared_directors", []),
            shared_cast=r_dict.get("shared_cast", []),
        )
        response_items.append(
            RecommendationItem(
                movie=card,
                score=item["score"],
                strategy=item.get("strategy", "content"),
                reason=reason,
            )
        )

    return response_items


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
