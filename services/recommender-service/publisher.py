import asyncio
import os
import urllib.parse

import aio_pika
from flix_common.contracts.lifecycle import (
    RecommenderReadyEvent,
    RecommenderReadyPayload,
)
from flix_common.logger import setup_logger
from flix_common.messaging import (
    EXCHANGE_SYSTEM_EVENTS,
    RK_RECOMMENDER_READY,
)
from flix_common.secrets import load_secret_optional

logger = setup_logger("recommender-service.publisher")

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


class RecommenderEventPublisher:
    """Publicador asíncrono del evento recommender.ready sobre system.events."""

    def __init__(self, amqp_url: str | None = None) -> None:
        self.amqp_url = amqp_url or get_rabbitmq_url()
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self._lock = asyncio.Lock()

    async def connect(self) -> None:
        """Establece conexión y obtiene el exchange system.events."""
        async with self._lock:
            if self.exchange is not None and not self.exchange.channel.is_closed:
                return
            logger.info(
                f"Conectando publicador a RabbitMQ en {RABBITMQ_HOST}:{RABBITMQ_PORT}..."
            )
            self.connection = await aio_pika.connect_robust(self.amqp_url)
            self.channel = await self.connection.channel()
            self.exchange = await self.channel.get_exchange(
                EXCHANGE_SYSTEM_EVENTS, ensure=False
            )
            logger.info(f"Exchange '{EXCHANGE_SYSTEM_EVENTS}' listo para emitir eventos.")

    async def close(self) -> None:
        """Cierra ordenadamente conexión y canal."""
        try:
            if self.channel and not self.channel.is_closed:
                await self.channel.close()
            if self.connection and not self.connection.is_closed:
                await self.connection.close()
        except Exception as e:
            logger.warning(f"Error cerrando publicador de eventos: {e}")

    async def publish_ready(
        self,
        total_movies: int,
        total_users: int,
        indexing_duration_s: float,
        data_version: str | None = None,
    ) -> None:
        """Publica el evento recommender.ready en system.events."""
        payload = RecommenderReadyPayload(
            index_size=total_movies,
            indexing_duration_s=round(indexing_duration_s, 3),
            total_movies=total_movies,
            total_users=total_users,
            data_version=data_version,
        )
        event = RecommenderReadyEvent(payload=payload)
        await self._publish(event.model_dump_json(), routing_key=RK_RECOMMENDER_READY)
        logger.info(
            f"Evento '{RK_RECOMMENDER_READY}' emitido "
            f"({total_movies} films, {total_users} users, "
            f"{indexing_duration_s:.2f}s, version={data_version})."
        )

    async def _publish(self, body_json: str, routing_key: str) -> None:
        if self.exchange is None:
            try:
                await self.connect()
            except (aio_pika.exceptions.AMQPError, OSError, ConnectionRefusedError) as e:
                logger.warning(
                    f"No se pudo conectar a RabbitMQ para emitir '{routing_key}': {e}"
                )
                return

        msg = aio_pika.Message(
            body=body_json.encode("utf-8"),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )
        assert self.exchange is not None
        await self.exchange.publish(msg, routing_key=routing_key)
