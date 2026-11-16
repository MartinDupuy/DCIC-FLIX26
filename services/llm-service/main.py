import os
import urllib.request
from typing import Any
from fastapi import FastAPI, Response, status
import pika

from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret

SERVICE_NAME = "llm-service"
RABBITMQ_USER = "llm_service"
SECRET_NAME = "llm_service_password"

logger = setup_logger(SERVICE_NAME)

app = FastAPI(title="LLM-Service", version="0.1.0")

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
    except Exception as e:
        logger.error(f"Error al conectar con RabbitMQ: {e}")
        return {
            "status": "disconnected",
            "error": str(e),
        }


def check_egress() -> dict[str, Any]:
    """Verifica que la red egress permite salir a internet sin consumir la API del LLM."""
    test_url = "https://www.google.com"
    try:
        req = urllib.request.Request(test_url, headers={"User-Agent": "dcic-flix-healthcheck"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            if resp.status in (200, 301, 302):
                return {"status": "connected", "target": test_url}
        return {"status": "connected", "target": test_url}
    except Exception as e:
        logger.warning(f"Verificación de egress falló: {e}")
        return {"status": "disconnected", "error": str(e)}


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    rabbit_status = check_rabbitmq()
    egress_status = check_egress()
    api_key_set = bool(os.getenv("LLM_API_KEY", "").strip())

    is_healthy = rabbit_status.get("status") == "connected" and egress_status.get("status") == "connected"
    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "rabbitmq": rabbit_status,
            "egress": egress_status,
            "api_key_configured": api_key_set,
        },
    )


@app.get("/")
def root():
    return {"service": SERVICE_NAME, "status": "running"}
