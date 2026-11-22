import os
from typing import Any

from fastapi import FastAPI, Response, status
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.rabbitmq import check_rabbitmq_health
from flix_common.secrets import load_secret

SERVICE_NAME = "recommender-service"
RABBITMQ_USER = "recommender_service"
SECRET_NAME = "recommender_service_password"

logger = setup_logger(SERVICE_NAME)

app = FastAPI(title="Recommender-Service", version="0.1.0")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))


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
