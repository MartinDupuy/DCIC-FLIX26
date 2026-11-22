"""Publicador asíncrono de eventos de ciclo de vida del proceso de curación."""

import aio_pika
from flix_common.contracts.lifecycle import (
    CleaningDoneEvent,
    CleaningDonePayload,
    CleaningProgressEvent,
    CleaningProgressPayload,
    DataReadyEvent,
    DataReadyPayload,
)
from flix_common.logger import setup_logger
from flix_common.messaging import (
    EXCHANGE_SYSTEM_EVENTS,
    RK_CLEANING_DONE,
    RK_CLEANING_PROGRESS,
    RK_DATA_READY,
)

logger = setup_logger("cleaning-events")


class LifecycleEventPublisher:
    """Publica eventos de progreso y finalización en el exchange system.events."""

    def __init__(self, connection_url: str) -> None:
        self.connection_url = connection_url
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None

    async def connect(self) -> None:
        """Establece conexión y obtiene el exchange de eventos del sistema."""
        self.connection = await aio_pika.connect_robust(self.connection_url)
        self.channel = await self.connection.channel()
        self.exchange = await self.channel.get_exchange(EXCHANGE_SYSTEM_EVENTS, ensure=False)

    async def close(self) -> None:
        """Cierra ordenadamente los recursos de mensajería."""
        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()

    async def publish_progress(self, phase: str, progress_pct: float, detail: str = "") -> None:
        """Emite un evento de avance porcentual en la curación."""
        event = CleaningProgressEvent(
            payload=CleaningProgressPayload(
                phase=phase,
                progress_pct=progress_pct,
                detail=detail,
            )
        )
        await self._publish(event.model_dump_json(), routing_key=RK_CLEANING_PROGRESS)
        logger.info(f"Progreso publicado [{progress_pct:.1f}%] Fase {phase}: {detail}")

    async def publish_done(
        self,
        total_movies_cleaned: int,
        total_reviews_cleaned: int,
        duration_s: float,
    ) -> None:
        """Emite los eventos de finalización (cleaning.done y data.ready)."""
        done_event = CleaningDoneEvent(
            payload=CleaningDonePayload(
                total_movies_cleaned=total_movies_cleaned,
                total_reviews_cleaned=total_reviews_cleaned,
                duration_s=duration_s,
            )
        )
        await self._publish(done_event.model_dump_json(), routing_key=RK_CLEANING_DONE)
        logger.info(
            f"Evento {RK_CLEANING_DONE} publicado "
            f"({total_movies_cleaned} pelis, {total_reviews_cleaned} reseñas)."
        )

        ready_event = DataReadyEvent(
            payload=DataReadyPayload(
                total_movies=total_movies_cleaned,
                total_reviews=total_reviews_cleaned,
                curation_duration_s=duration_s,
            )
        )
        await self._publish(ready_event.model_dump_json(), routing_key=RK_DATA_READY)
        logger.info(f"Evento {RK_DATA_READY} publicado para el ecosistema.")

    async def _publish(self, body_json: str, routing_key: str) -> None:
        if self.exchange is None:
            try:
                await self.connect()
            except (aio_pika.exceptions.AMQPError, OSError, ConnectionRefusedError) as e:
                logger.warning(f"No se pudo publicar evento de ciclo de vida ({routing_key}): {e}")
                return

        msg = aio_pika.Message(
            body=body_json.encode("utf-8"),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )
        assert self.exchange is not None
        await self.exchange.publish(msg, routing_key=routing_key)
