import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from consumer import RecommenderLifecycleConsumer
from fastapi import FastAPI, Response, status
from flix_common.client import DataReaderClient
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.rabbitmq import check_rabbitmq_health
from flix_common.secrets import load_secret, load_secret_optional
from state import RecommenderState

SERVICE_NAME = "recommender-service"
RABBITMQ_USER = "recommender_service"
SECRET_NAME = "recommender_service_password"

logger = setup_logger(SERVICE_NAME)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
DATA_READER_URL = os.getenv("DATA_READER_URL", "http://data-reader:8000")

recommender_state = RecommenderState()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info(f"Iniciando {SERVICE_NAME}...")

    # 1. Iniciar consumidor de ciclo de vida en segundo plano
    consumer = RecommenderLifecycleConsumer(state=recommender_state)
    consumer_task = asyncio.create_task(consumer.run())
    app.state.consumer = consumer
    app.state.consumer_task = consumer_task

    # 2. Verificar estado de curación para Warm Start (§4.B)
    async def check_curation_on_startup() -> None:
        try:
            token = load_secret_optional("recommender_token") or os.getenv("DATA_READER_TOKEN")
            client = DataReaderClient(base_url=DATA_READER_URL, token=token, timeout=5.0)
            curation_state = await asyncio.to_thread(client.get_curation_state)
            if curation_state and curation_state.get("completed") is True:
                logger.info(
                    "Warm start: datos saneados en data-reader. Disparando carga..."
                )
                await recommender_state.trigger_indexing(trigger_source="warm_start")
            else:
                logger.info(
                    "Cold start: datos aún no saneados. Esperando señal lifecycle.data.ready..."
                )
        except Exception as e:
            logger.warning(
                f"No se pudo consultar estado inicial de curación en data-reader: {e}. "
                "Permaneciendo en estado 'waiting' hasta recibir evento."
            )

    asyncio.create_task(check_curation_on_startup())

    try:
        yield
    finally:
        logger.info(f"Apagando {SERVICE_NAME}...")
        consumer.stop()
        if not consumer_task.done():
            consumer_task.cancel()
            await asyncio.gather(consumer_task, return_exceptions=True)
        await consumer.close()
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
            "rabbitmq": rabbit_status,
        },
    )


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
