"""Punto de entrada de cleaning-agent con lifespan y supervisión en /health."""

import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any

import pika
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
    rabbit_pass = load_secret(SECRET_NAME)
    credentials = pika.PlainCredentials(RABBITMQ_USER, rabbit_pass)
    parameters = pika.ConnectionParameters(
        host=RABBITMQ_HOST,
        port=RABBITMQ_PORT,
        credentials=credentials,
        connection_attempts=3,
        retry_delay=1,
    )
    try:
        connection = pika.BlockingConnection(parameters)
        connection.close()
        return {
            "status": "connected",
            "user": RABBITMQ_USER,
        }
    except (pika.exceptions.AMQPError, OSError) as e:
        logger.error(f"Error al conectar con RabbitMQ: {e}")
        return {
            "status": "disconnected",
            "error": str(e),
        }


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


async def run_curation_task() -> None:
    """Ejecuta el pipeline de curación en segundo plano al iniciar el servicio."""
    pipeline_runtime_info["status"] = "running"
    pipeline_runtime_info["phase"] = "starting"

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
    except asyncio.CancelledError:
        logger.info("Tarea de curación cancelada durante el apagado.")
        pipeline_runtime_info["status"] = "cancelled"
        raise
    except (
        DataReaderClientError,
        DataWriterClientError,
        OSError,
        RuntimeError,
        ValueError,
        AttributeError,
        TypeError,
        Exception,
    ) as e:
        logger.exception("Fallo durante la ejecución del pipeline de curación")
        pipeline_runtime_info["status"] = "error"
        pipeline_runtime_info["error"] = str(e)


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
