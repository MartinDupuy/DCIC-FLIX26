import os
from typing import Any

import pika
from fastapi import FastAPI, Response, status

from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret

SERVICE_NAME = "cleaning-agent"
RABBITMQ_USER = "cleaning_agent"
SECRET_NAME = "cleaning_agent_password"

logger = setup_logger(SERVICE_NAME)

app = FastAPI(title="Cleaning-Agent", version="0.1.0")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))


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


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    rabbit_status = check_rabbitmq()

    is_healthy = rabbit_status.get("status") == "connected"
    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "rabbitmq": rabbit_status,
        },
    )


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
