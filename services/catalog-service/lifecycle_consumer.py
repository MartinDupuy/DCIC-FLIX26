import asyncio
import json
import os
import urllib.parse
from typing import Any

import aio_pika
from flix_common.contracts.lifecycle import (
    CleaningDoneEvent,
    CleaningProgressEvent,
    DataReadyEvent,
    RecommenderReadyEvent,
)
from flix_common.logger import setup_logger
from flix_common.messaging import (
    QUEUE_LIFECYCLE_CATALOG,
    RK_CLEANING_DONE,
    RK_CLEANING_PROGRESS,
    RK_DATA_READY,
    RK_RECOMMENDER_READY,
)
from flix_common.secrets import load_secret_optional
from pydantic import ValidationError
from state_machine import CatalogStateMachine

logger = setup_logger("catalog-service.lifecycle")

RABBITMQ_USER = os.getenv("RABBITMQ_USER", "catalog_service")
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))


def get_rabbitmq_url() -> str:
    """Construye la URL AMQP para catalog-service leyendo la contraseña de secretos."""
    password = (
        load_secret_optional("catalog_service_password") or os.getenv("RABBITMQ_PASS") or "guest"
    )
    enc_user = urllib.parse.quote_plus(RABBITMQ_USER)
    enc_pass = urllib.parse.quote_plus(password)
    return f"amqp://{enc_user}:{enc_pass}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"


class LifecycleConsumer:
    """Consumidor asíncrono de eventos de ciclo de vida para catalog-service."""

    def __init__(
        self,
        state_machine: CatalogStateMachine,
        amqp_url: str | None = None,
    ) -> None:
        self.state_machine = state_machine
        self.amqp_url = amqp_url or get_rabbitmq_url()
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.queue: aio_pika.abc.AbstractQueue | None = None
        self._consume_task: asyncio.Task[None] | None = None
        self._running = False

    async def connect(self) -> None:
        """Establece conexión y obtiene la cola durable lifecycle.catalog."""
        logger.info(
            f"Conectando a RabbitMQ para ciclo de vida en {RABBITMQ_HOST}:{RABBITMQ_PORT}..."
        )
        self.connection = await aio_pika.connect_robust(self.amqp_url)
        self.channel = await self.connection.channel()
        # Obtener cola preexistente sin redeclarar argumentos
        self.queue = await self.channel.get_queue(QUEUE_LIFECYCLE_CATALOG, ensure=False)
        logger.info(f"Cola {QUEUE_LIFECYCLE_CATALOG} obtenida correctamente")

    def process_event(self, routing_key: str, data: dict[str, Any]) -> None:
        """Despacha un evento deserializado hacia la máquina de estados."""
        event_type = data.get("event_type") or routing_key

        if event_type == RK_CLEANING_PROGRESS:
            try:
                evt_prog = CleaningProgressEvent.model_validate(data)
                self.state_machine.on_cleaning_progress(
                    step=evt_prog.payload.phase,
                    percentage=evt_prog.payload.progress_pct,
                    message=evt_prog.payload.detail,
                )
            except (ValidationError, ValueError, TypeError) as e:
                # Fallback tolerante si viene payload plano
                payload = data.get("payload", {})
                self.state_machine.on_cleaning_progress(
                    step=str(payload.get("phase", "cleaning")),
                    percentage=float(payload.get("progress_pct", 0.0)),
                    message=str(payload.get("detail", "")),
                )
                logger.debug(f"Evento de progreso procesado con fallback: {e}")

        elif event_type == RK_CLEANING_DONE:
            try:
                evt_done = CleaningDoneEvent.model_validate(data)
                self.state_machine.on_cleaning_done(duration_s=evt_done.payload.duration_s)
            except (ValidationError, ValueError, TypeError):
                payload = data.get("payload", {})
                self.state_machine.on_cleaning_done(duration_s=payload.get("duration_s"))

        elif event_type == RK_DATA_READY:
            try:
                evt_ready = DataReadyEvent.model_validate(data)
                self.state_machine.on_data_ready()
                logger.info(
                    f"Datos listos reportados por {evt_ready.source}: "
                    f"{evt_ready.payload.total_movies} películas, "
                    f"{evt_ready.payload.total_reviews} reseñas"
                )
            except (ValidationError, ValueError, TypeError):
                self.state_machine.on_data_ready()

        elif event_type == RK_RECOMMENDER_READY:
            try:
                RecommenderReadyEvent.model_validate(data)
                self.state_machine.on_recommender_ready()
            except (ValidationError, ValueError, TypeError):
                self.state_machine.on_recommender_ready()

        else:
            logger.debug(f"Mensaje ignorado con routing_key desconocida: {routing_key}")

    async def _consume_loop(self) -> None:
        """Bucle de consumo de mensajes con confirmación explícita (ack)."""
        assert self.queue is not None
        try:
            async with self.queue.iterator() as queue_iter:
                async for message in queue_iter:
                    routing_key = message.routing_key or ""
                    try:
                        body_str = message.body.decode("utf-8")
                        data = json.loads(body_str)
                        self.process_event(routing_key, data)
                    except (json.JSONDecodeError, UnicodeDecodeError, ValueError) as e:
                        logger.warning(
                            f"Mensaje malformado en {QUEUE_LIFECYCLE_CATALOG} ({e}): "
                            f"{message.body[:200]!r}"
                        )
                    finally:
                        # Los eventos son informativos e idempotentes; siempre se hace ack
                        await message.ack()
        except asyncio.CancelledError:
            logger.info("Bucle de consumo de ciclo de vida cancelado ordenadamente")
        except (aio_pika.exceptions.AMQPError, OSError):
            logger.exception("Error en bucle de consumo de ciclo de vida")

    def start(self) -> asyncio.Task[None]:
        """Inicia la tarea asíncrona de consumo en background."""
        if self._consume_task is None or self._consume_task.done():
            self._running = True
            self._consume_task = asyncio.create_task(self._consume_loop())
        return self._consume_task

    async def stop(self) -> None:
        """Detiene el consumidor y cierra los recursos de red."""
        self._running = False
        if self._consume_task and not self._consume_task.done():
            self._consume_task.cancel()
            try:
                await self._consume_task
            except asyncio.CancelledError:
                pass

        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()
        logger.info("Consumidor de ciclo de vida detenido y conexiones cerradas")
