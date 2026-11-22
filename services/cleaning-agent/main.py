"""Punto de entrada de cleaning-agent con lifespan y supervisión en /health."""

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any, Callable

from events import LifecycleEventPublisher
from fastapi import FastAPI, Response, status
from flix_common.client import (
    DataReaderClient,
    DataReaderClientError,
    DataWriterClient,
    DataWriterClientError,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.rabbitmq import check_rabbitmq_health
from flix_common.secrets import load_secret
from llm_orchestrator import LlmImputationOrchestrator
from pipeline import CleaningPipeline

SERVICE_NAME = "cleaning-agent"
RABBITMQ_USER = "cleaning_agent"
SECRET_NAME = "cleaning_agent_password"
TOKEN_SECRET_NAME = "cleaning_agent_token"

logger = setup_logger(SERVICE_NAME)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
DATA_READER_URL = os.getenv("DATA_READER_URL", "http://data-reader:8000")
DATA_WRITER_URL = os.getenv("DATA_WRITER_URL", "http://data-writer:8000")

# Estado global supervisable del pipeline
pipeline_runtime_info: dict[str, Any] = {
    "status": "idle",
    "phase": "pending",
    "error": None,
}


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


def check_data_reader() -> dict[str, Any]:
    token = load_secret(TOKEN_SECRET_NAME)
    client = DataReaderClient(base_url=DATA_READER_URL, token=token, timeout=3.0)
    try:
        res = client.check_health()
        return {"status": "connected", "details": res}
    except (DataReaderClientError, OSError) as e:
        return {"status": "disconnected", "error": str(e)}


def check_data_writer() -> dict[str, Any]:
    token = load_secret(TOKEN_SECRET_NAME)
    client = DataWriterClient(base_url=DATA_WRITER_URL, token=token, timeout=3.0)
    try:
        res = client.check_health()
        return {"status": "connected", "details": res}
    except (DataWriterClientError, OSError) as e:
        return {"status": "disconnected", "error": str(e)}


MAX_RETRIES = int(os.getenv("CURATION_MAX_RETRIES", "5"))
RETRY_BASE_DELAY = float(os.getenv("CURATION_RETRY_DELAY", "2.0"))


def terminate_process(code: int = 1) -> None:
    """Termina el proceso para que la política restart de Docker lo reinicie (FIX-R5)."""
    os._exit(code)


async def run_curation_task(
    exit_fn: Callable[[int], None] = terminate_process,
    max_retries: int = MAX_RETRIES,
    base_delay: float = RETRY_BASE_DELAY,
) -> None:
    """Ejecuta el pipeline de curación con reintentos y finalización ante fallo (FIX-R5)."""
    pipeline_runtime_info["status"] = "running"
    pipeline_runtime_info["phase"] = "starting"

    retry_count = 0
    while retry_count < max_retries:
        try:
            token = load_secret(TOKEN_SECRET_NAME)
            rabbit_pass = load_secret(SECRET_NAME)
            amqp_url = f"amqp://{RABBITMQ_USER}:{rabbit_pass}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"

            reader = DataReaderClient(base_url=DATA_READER_URL, token=token)
            writer = DataWriterClient(base_url=DATA_WRITER_URL, token=token)
            orchestrator = LlmImputationOrchestrator(connection_url=amqp_url)
            publisher = LifecycleEventPublisher(connection_url=amqp_url)

            pipeline = CleaningPipeline(
                data_reader=reader,
                data_writer=writer,
                llm_orchestrator=orchestrator,
                event_publisher=publisher,
            )

            res = await pipeline.run()
            pipeline_runtime_info["status"] = "completed"
            pipeline_runtime_info["phase"] = "done"
            pipeline_runtime_info["details"] = res
            logger.info("Pipeline de curación finalizado con éxito desde lifespan.")
            return
        except asyncio.CancelledError:
            logger.info("Tarea de curación cancelada durante el apagado.")
            pipeline_runtime_info["status"] = "cancelled"
            raise
        except (DataReaderClientError, DataWriterClientError, OSError, ConnectionRefusedError) as e:
            retry_count += 1
            delay = base_delay * (2 ** (retry_count - 1))
            logger.warning(
                f"Fallo recuperable en curación (intento {retry_count}/{max_retries}): {e}. "
                f"Reintentando en {delay:.1f}s..."
            )
            pipeline_runtime_info["status"] = "retrying"
            pipeline_runtime_info["error"] = str(e)
            pipeline_runtime_info["retry_count"] = retry_count
            await asyncio.sleep(delay)
        except Exception as e:
            logger.critical(f"Fallo no recuperable en pipeline de curación: {e}", exc_info=True)
            pipeline_runtime_info["status"] = "error"
            pipeline_runtime_info["error"] = str(e)
            break

    logger.critical(
        f"Agotados los {max_retries} reintentos de curación o error fatal. "
        "Terminando proceso para recuperación por Docker (restart: unless-stopped)."
    )
    exit_fn(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Iniciar la tarea de curación en background
    task = asyncio.create_task(run_curation_task())
    app.state.curation_task = task
    yield
    # Cancelar y esperar la tarea al apagar si aún continúa
    if hasattr(app.state, "curation_task") and not app.state.curation_task.done():
        app.state.curation_task.cancel()
        try:
            await app.state.curation_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Cleaning-Agent", version="0.1.0", lifespan=lifespan)


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    rabbit_status = check_rabbitmq()
    reader_status = check_data_reader()
    writer_status = check_data_writer()

    is_healthy = (
        rabbit_status.get("status") == "connected"
        and reader_status.get("status") == "connected"
        and writer_status.get("status") == "connected"
        and pipeline_runtime_info.get("status") != "error"
    )

    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "rabbitmq": rabbit_status,
            "data_reader": reader_status,
            "data_writer": writer_status,
            "pipeline": pipeline_runtime_info,
        },
    )


@app.get("/")
def root() -> dict[str, Any]:
    return {
        "service": SERVICE_NAME,
        "status": "running",
        "pipeline_status": pipeline_runtime_info.get("status"),
    }
