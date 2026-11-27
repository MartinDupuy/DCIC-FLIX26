import asyncio
import json
import os
import urllib.parse
from typing import Any

import aio_pika
from flix_common.logger import setup_logger
from flix_common.messaging import (
    QUEUE_LIFECYCLE_RECOMMENDER,
    RK_DATA_READY,
    RK_REVIEW_PERSISTED,
)
from flix_common.secrets import load_secret_optional
from state import RecommenderState

logger = setup_logger("recommender-service.consumer")

RABBITMQ_USER = os.getenv("RABBITMQ_USER", "recommender_service")
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))


def get_rabbitmq_url() -> str:
    password = (
        load_secret_optional("recommender_service_password")
        or os.getenv("RABBITMQ_PASS")
        or "guest"
    )
    enc_user = urllib.parse.quote_plus(RABBITMQ_USER)
    enc_pass = urllib.parse.quote_plus(password)
    return f"amqp://{enc_user}:{enc_pass}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"


class RecommenderLifecycleConsumer:
    """Consumidor asíncrono para la cola lifecycle.recommender."""

    def __init__(
        self,
        state: RecommenderState,
        amqp_url: str | None = None,
    ) -> None:
        self.state = state
        self.amqp_url = amqp_url or get_rabbitmq_url()
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.queue: aio_pika.abc.AbstractQueue | None = None
        self._consume_task: asyncio.Task[None] | None = None
        self._running = False

    async def connect(self) -> None:
        """Conecta a RabbitMQ y vincula la cola durable lifecycle.recommender."""
        logger.info(
            f"Conectando a RabbitMQ para ciclo de vida en {RABBITMQ_HOST}:{RABBITMQ_PORT}..."
        )
        self.connection = await aio_pika.connect_robust(self.amqp_url)
        self.channel = await self.connection.channel()
        self.queue = await self.channel.get_queue(QUEUE_LIFECYCLE_RECOMMENDER, ensure=False)
        logger.info(f"Cola {QUEUE_LIFECYCLE_RECOMMENDER} obtenida correctamente.")

    async def process_event(self, routing_key: str, data: dict[str, Any]) -> None:
        """Procesa un evento deserializado y dispara la carga si corresponde."""
        event_type = data.get("event_type") or routing_key
        logger.info(f"Evento recibido en lifecycle.recommender: '{event_type}'")

        if event_type == RK_DATA_READY:
            data_version = data.get("payload", {}).get("data_version")
            await self.state.trigger_indexing(
                trigger_source=f"event:{event_type}",
                data_version=data_version,
            )
        elif event_type == RK_REVIEW_PERSISTED:
            payload = data.get("payload", {})
            await self.state.apply_review_persisted(
                event_id=data.get("event_id"),
                user_id=payload.get("user_id"),
                movie_id=payload.get("movie_id"),
                rating=payload.get("rating"),
                review_id=payload.get("review_id"),
            )

    async def run(self) -> None:
        """Bucle principal de consumo de mensajes."""
        self._running = True
        try:
            await self.connect()
            if self.queue is None:
                raise RuntimeError("Cola de ciclo de vida no inicializada")

            async with self.queue.iterator() as queue_iter:
                async for message in queue_iter:
                    if not self._running:
                        break
                    async with message.process():
                        try:
                            body = json.loads(message.body.decode())
                            rk = message.routing_key or ""
                            await self.process_event(rk, body)
                        except Exception as e:
                            logger.error(f"Error procesando mensaje en lifecycle.recommender: {e}")
        except asyncio.CancelledError:
            logger.info("Consumidor de ciclo de vida cancelado.")
        except Exception as e:
            logger.error(f"Fallo en bucle del consumidor de ciclo de vida: {e}")

    def stop(self) -> None:
        self._running = False

    async def close(self) -> None:
        self.stop()
        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()
        logger.info("Conexión de RabbitMQ del consumidor cerrada.")
