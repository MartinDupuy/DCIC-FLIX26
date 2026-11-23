"""Consumidor asíncrono de interacciones para data-writer (§7.4, E4-P1, E4-P2, E4-P3, E4-P8)."""

import asyncio
import json
import os
import urllib.parse
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import aio_pika
from flix_common.contracts.interaction import UserInteraction
from flix_common.contracts.lifecycle import ReviewPersistedEvent, ReviewPersistedPayload
from flix_common.logger import setup_logger
from flix_common.messaging import (
    EXCHANGE_INTERACTIONS_DLX,
    EXCHANGE_SYSTEM_EVENTS,
    QUEUE_INTERACTIONS,
    RK_REVIEW_PERSISTED,
    ROUTING_KEY_INTERACTIONS_FAILED,
)
from flix_common.secrets import load_secret_optional
from pymongo.database import Database
from pymongo.errors import ConnectionFailure, PyMongoError

logger = setup_logger("data-writer.consumer")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "data_writer")
RABBIT_SECRET_NAME = "data_writer_password"


def get_rabbitmq_url() -> str:
    """Construye la URL AMQP para data_writer leyendo la contraseña de secretos o entorno."""
    password = (
        load_secret_optional(RABBIT_SECRET_NAME) or os.getenv("RABBITMQ_PASS") or "guest"
    )
    enc_user = urllib.parse.quote_plus(RABBITMQ_USER)
    enc_pass = urllib.parse.quote_plus(password)
    return f"amqp://{enc_user}:{enc_pass}@{RABBITMQ_HOST}:{RABBITMQ_PORT}/"


def get_retry_count(headers: dict[str, Any] | None) -> int:
    """Extrae la cantidad de reintentos acumulados desde la cabecera x-death de RabbitMQ."""
    if not headers or "x-death" not in headers:
        return 0
    x_death = headers.get("x-death")
    if isinstance(x_death, list):
        for entry in x_death:
            if isinstance(entry, dict) and entry.get("queue") == QUEUE_INTERACTIONS:
                return int(entry.get("count", 0))
    return 0


def persist_interaction_document(db: Database, msg: UserInteraction) -> str | None:
    """Persiste o actualiza la reseña en MongoDB respetando orden temporal por submitted_at."""
    payload = msg.payload
    user_id = payload.user_id
    movie_id = payload.movie_id
    rating = payload.rating
    comment = payload.comment
    interaction_id = payload.idempotency_key or msg.message_id

    msg_dt = msg.timestamp
    if msg_dt.tzinfo is None:
        msg_dt = msg_dt.replace(tzinfo=timezone.utc)

    # E4-P1 y E4-P2: Búsqueda de reseña previa por la clave única (user_id, movie_id)
    existing = db.reviews.find_one({"user_id": user_id, "movie_id": movie_id})
    if existing:
        existing_raw = existing.get("submitted_at") or existing.get("date")
        existing_dt: datetime | None = None
        if isinstance(existing_raw, str):
            try:
                existing_dt = datetime.fromisoformat(existing_raw)
            except ValueError:
                existing_dt = None
        elif isinstance(existing_raw, datetime):
            existing_dt = existing_raw

        if existing_dt:
            if existing_dt.tzinfo is None:
                existing_dt = existing_dt.replace(tzinfo=timezone.utc)
            # Si el documento en base es más reciente, ignorar el mensaje viejo desordenado
            if existing_dt >= msg_dt:
                logger.info(
                    f"Ignorando interacción previa o duplicada {interaction_id}: "
                    f"fecha en base ({existing_dt}) >= fecha de mensaje ({msg_dt})"
                )
                return str(existing.get("_id") or existing.get("id"))

        # Reemplazar la reseña existente (el último voto gana)
        db.reviews.update_one(
            {"_id": existing["_id"]},
            {
                "$set": {
                    "rating": rating,
                    "comment": comment,
                    "date": msg_dt,
                    "submitted_at": msg_dt,
                    "interaction_id": interaction_id,
                }
            },
        )
        logger.info(f"Reseña actualizada para usuario {user_id} en película {movie_id}")
        return str(existing["_id"])

    # Si es nueva, recuperar metadatos del usuario de reseñas previas para coherencia del dataset
    user_doc = db.reviews.find_one(
        {"user_id": user_id, "user_name": {"$nin": [None, ""]}}
    )
    user_name = user_doc.get("user_name") if user_doc else None
    user_email = user_doc.get("user_email") if user_doc else None

    new_doc = {
        "movie_id": movie_id,
        "user_id": user_id,
        "user_name": user_name,
        "user_email": user_email,
        "rating": rating,
        "comment": comment,
        "date": msg_dt,
        "submitted_at": msg_dt,
        "interaction_id": interaction_id,
    }
    res = db.reviews.insert_one(new_doc)
    logger.info(
        f"Nueva reseña {res.inserted_id} insertada para usuario {user_id} en película {movie_id}"
    )
    return str(res.inserted_id)


class InteractionConsumer:
    """Consumidor desacoplado con ack manual, prefetch y dead-lettering de 3 intentos."""

    def __init__(
        self,
        db_getter: Callable[[], Database],
        amqp_url: str | None = None,
        prefetch_count: int = 10,
    ) -> None:
        self.db_getter = db_getter
        self.amqp_url = amqp_url or get_rabbitmq_url()
        self.prefetch_count = prefetch_count
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.queue: aio_pika.abc.AbstractQueue | None = None
        self.dlx_exchange: aio_pika.abc.AbstractExchange | None = None
        self.events_exchange: aio_pika.abc.AbstractExchange | None = None
        self._running = False

    async def connect(self) -> None:
        """Establece conexión con RabbitMQ, prefetch y exchanges."""
        self.connection = await aio_pika.connect_robust(self.amqp_url)
        self.channel = await self.connection.channel()
        await self.channel.set_qos(prefetch_count=self.prefetch_count)
        self.queue = await self.channel.get_queue(QUEUE_INTERACTIONS, ensure=False)
        self.dlx_exchange = await self.channel.get_exchange(
            EXCHANGE_INTERACTIONS_DLX, ensure=False
        )
        self.events_exchange = await self.channel.get_exchange(
            EXCHANGE_SYSTEM_EVENTS, ensure=False
        )

    async def start(self) -> None:
        """Inicia el bucle de consumo resiliente con reconexión automática."""
        self._running = True
        while self._running:
            try:
                await self.connect()
                assert self.queue is not None
                logger.info(f"Consumidor escuchando en cola '{QUEUE_INTERACTIONS}'")
                async with self.queue.iterator() as queue_iter:
                    async for message in queue_iter:
                        if not self._running:
                            break
                        await self.process_message(message)
            except asyncio.CancelledError:
                break
            except Exception as e:
                if not self._running:
                    break
                logger.warning(
                    f"Fallo de conexión o lectura en broker: {e}. Reintentando en 3s..."
                )
                await asyncio.sleep(3.0)

    async def stop(self) -> None:
        """Detiene ordenadamente el consumidor."""
        self._running = False
        await self.close()

    async def close(self) -> None:
        """Cierra canales y conexiones abiertas."""
        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()

    async def _send_to_failed(
        self, message: aio_pika.abc.AbstractIncomingMessage, reason: str
    ) -> None:
        """Enruta mensajes irrecuperables o malformados hacia la cola interactions.failed."""
        if self.dlx_exchange is None:
            return
        failed_msg = aio_pika.Message(
            body=message.body,
            content_type=message.content_type or "application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            headers={
                **(message.headers or {}),
                "x-failure-reason": reason,
                "x-failed-at": datetime.now(timezone.utc).isoformat(),
            },
        )
        await self.dlx_exchange.publish(
            failed_msg, routing_key=ROUTING_KEY_INTERACTIONS_FAILED
        )

    async def publish_persisted_event(
        self, review_id: str, movie_id: str, user_id: str, rating: int
    ) -> None:
        """Emite evento review.persisted en system.events tras persistir en base (E4-P8)."""
        if self.events_exchange is None:
            return
        event = ReviewPersistedEvent(
            payload=ReviewPersistedPayload(
                review_id=review_id,
                movie_id=movie_id,
                user_id=user_id,
                rating=rating,
            )
        )
        event_msg = aio_pika.Message(
            body=event.model_dump_json().encode("utf-8"),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )
        await self.events_exchange.publish(event_msg, routing_key=RK_REVIEW_PERSISTED)
        logger.info(
            f"Evento '{RK_REVIEW_PERSISTED}' emitido para reseña {review_id} "
            f"(usuario: {user_id}, peli: {movie_id})"
        )

    async def process_message(
        self, message: aio_pika.abc.AbstractIncomingMessage
    ) -> None:
        """Procesa una interacción con clasificación estricta de errores y ack manual."""
        # 1. Parseo y validación de contrato
        try:
            body_text = message.body.decode("utf-8")
            data = json.loads(body_text)
            user_interaction = UserInteraction.model_validate(data)
            payload = user_interaction.payload
        except Exception as parse_err:
            logger.error(
                f"Mensaje malformado o inválido recibido en '{QUEUE_INTERACTIONS}': {parse_err}"
            )
            await self._send_to_failed(message, reason=f"Malformed: {parse_err}")
            await message.ack()
            return

        # 2. Persistencia en MongoDB con upsert
        try:
            db = self.db_getter()
            review_id = persist_interaction_document(db, user_interaction)
        except (PyMongoError, OSError, ConnectionFailure) as db_err:
            logger.warning(
                f"Error transitorio en {user_interaction.message_id}: {db_err}"
            )
            retry_count = get_retry_count(message.headers)
            if retry_count < 3:
                logger.info(
                    f"Reintentando interacción {user_interaction.message_id} "
                    f"(intento previo {retry_count}/3)"
                )
                # Dead-letter a interactions.dlx -> interactions.retry con TTL 5s
                await message.reject(requeue=False)
            else:
                logger.error(
                    f"Interacción {user_interaction.message_id} superó los 3 reintentos. "
                    "Enviando a interactions.failed."
                )
                await self._send_to_failed(
                    message, reason=f"Max retries exceeded: {db_err}"
                )
                await message.ack()
            return
        except Exception as unk_err:
            logger.error(
                f"Error irrecuperable con interacción {user_interaction.message_id}: {unk_err}"
            )
            await self._send_to_failed(
                message, reason=f"Unrecoverable error: {unk_err}"
            )
            await message.ack()
            return

        # 3. Notificación de evento persistido
        if review_id:
            try:
                await self.publish_persisted_event(
                    review_id=review_id,
                    movie_id=payload.movie_id,
                    user_id=payload.user_id,
                    rating=payload.rating,
                )
            except Exception as pub_err:
                logger.warning(
                    f"Fallo al publicar review.persisted para {review_id}: {pub_err}"
                )

        # 4. Confirmación exitosa
        await message.ack()
