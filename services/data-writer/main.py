import os
from typing import Any
from fastapi import FastAPI, Response, status
import pika
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret

logger = setup_logger("data-writer")

app = FastAPI(title="Data-Writer Service", version="0.1.0")

MONGO_HOST = os.getenv("MONGO_HOST", "mongo")
MONGO_PORT = int(os.getenv("MONGO_PORT", "27017"))
MONGO_DB = os.getenv("MONGO_DB", "peliculas-proyectos")
MONGO_USER = os.getenv("MONGO_USER", "writer_user")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "data_writer")


def check_mongo() -> dict[str, Any]:
    mongo_pass = load_secret("mongo_writer_password")
    uri = f"mongodb://{MONGO_USER}:{mongo_pass}@{MONGO_HOST}:{MONGO_PORT}/{MONGO_DB}?authSource={MONGO_DB}"
    client: MongoClient = MongoClient(uri, serverSelectionTimeoutMS=3000)
    try:
        db = client[MONGO_DB]
        db.command("ping")

        # Verificar rol asignado
        conn_status = db.command("connectionStatus")
        roles = conn_status.get("authInfo", {}).get("authenticatedUserRoles", [])
        role_name = "readWrite"
        for r in roles:
            if r.get("db") == MONGO_DB:
                role_name = r.get("role", "readWrite")

        # Comprobación de escritura: insertar y eliminar un registro de prueba en colección de control
        test_doc = {"_probe": True, "service": "data-writer"}
        insert_res = db.service_health_probes.insert_one(test_doc)
        db.service_health_probes.delete_one({"_id": insert_res.inserted_id})

        return {
            "status": "connected",
            "role": role_name,
            "database": MONGO_DB,
        }
    except PyMongoError as e:
        logger.error(f"Error al conectar con MongoDB: {e}")
        return {
            "status": "disconnected",
            "error": str(e),
        }
    finally:
        client.close()


def check_rabbitmq() -> dict[str, Any]:
    rabbit_pass = load_secret("data_writer_password")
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


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    mongo_status = check_mongo()
    rabbit_status = check_rabbitmq()

    is_healthy = (
        mongo_status.get("status") == "connected"
        and rabbit_status.get("status") == "connected"
        and mongo_status.get("role") == "readWrite"
    )

    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service="data-writer",
        status=current_status,
        details={
            "mongo": mongo_status,
            "rabbitmq": rabbit_status,
        },
    )


@app.get("/")
def root():
    return {"service": "data-writer", "status": "running"}
