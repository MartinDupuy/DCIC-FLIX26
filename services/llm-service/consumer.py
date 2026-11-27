"""Consumidor asíncrono para el canal de inferencia de ratings sobre RabbitMQ."""

import asyncio
import json
import os
from collections.abc import Callable
from typing import Any

import aio_pika
from flix_common.contracts.llm import (
    ImputationFailure,
    ImputationFailureReason,
    LlmBatchError,
    LlmImputationRequest,
    LlmImputationResponse,
    LlmImputationResponsePayload,
)
from flix_common.logger import setup_logger
from flix_common.messaging import (
    EXCHANGE_LLM,
    QUEUE_LLM_REQUESTS,
    QUEUE_LLM_RESPONSES,
)
from provider import LlmProvider
from pydantic import ValidationError

logger = setup_logger("llm-consumer")
DEFAULT_LLM_CONCURRENCY = max(1, int(os.getenv("LLM_CONCURRENCY", "4")))


class LlmConsumer:
    """Consumidor asíncrono nativo con aio-pika para la cola llm.requests."""

    def __init__(
        self,
        connection_url: str,
        provider: LlmProvider,
        prefetch_count: int = DEFAULT_LLM_CONCURRENCY,
        ready_event: asyncio.Event | None = None,
        readiness_error_getter: Callable[[], str | None] | None = None,
    ) -> None:
        self.connection_url = connection_url
        self.provider = provider
        self.prefetch_count = prefetch_count
        self.ready_event = ready_event
        self.readiness_error_getter = readiness_error_getter
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self.queue: aio_pika.abc.AbstractQueue | None = None
        self._stop_event = asyncio.Event()
        self.is_connected = False
        self.is_running = False

    async def connect(self) -> None:
        """Establece conexión y canal robustos con RabbitMQ."""
        self.connection = await aio_pika.connect_robust(self.connection_url)
        self.channel = await self.connection.channel()
        await self.channel.set_qos(prefetch_count=self.prefetch_count)
        # Obtener exchange y cola existentes declarados por broker-init sin violar configure='^$'
        self.exchange = await self.channel.get_exchange(
            EXCHANGE_LLM,
            ensure=False,
        )
        self.queue = await self.channel.get_queue(
            QUEUE_LLM_REQUESTS,
            ensure=False,
        )
        self.is_connected = True

    async def close(self) -> None:
        """Cierra ordenadamente los recursos de conexión."""
        self.is_connected = False
        self.is_running = False
        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()

    def stop(self) -> None:
        """Señala detención ordenada del bucle de consumo."""
        self._stop_event.set()

    async def process_message(
        self,
        message: aio_pika.abc.AbstractIncomingMessage,
    ) -> bool:
        """Procesa un mensaje individual con validación estricta y orden seguro de ACK.

        Devuelve True si el mensaje fue procesado (y se publicó respuesta con ACK),
        o False si fue rechazado sin reencolado (mensaje malformado).
        """
        # 1. Parseo y validación de contrato de entrada
        try:
            body_str = message.body.decode("utf-8")
            raw_data: Any = json.loads(body_str)
            req = LlmImputationRequest.model_validate(raw_data)
        except (json.JSONDecodeError, UnicodeDecodeError, ValidationError, TypeError) as e:
            logger.error(
                f"Mensaje malformado o no conforme al contrato en {QUEUE_LLM_REQUESTS}: {e}. "
                "Rechazando sin requeue."
            )
            await message.reject(requeue=False)
            return False

        correlation_id = message.correlation_id or req.message_id
        batch_id = req.payload.batch_id
        logger.info(
            f"Procesando lote {batch_id} con {len(req.payload.reviews)} reseñas "
            f"(correlation_id={correlation_id})"
        )

        try:
            # 2. Invocación al proveedor LLM (o error inmediato si falló la preparación del modelo)
            readiness_err = (
                self.readiness_error_getter() if self.readiness_error_getter is not None else None
            )
            if readiness_err:
                payload = None
                err = LlmBatchError(
                    code="MODEL_NOT_READY",
                    detail=readiness_err,
                    retryable=False,
                )
            else:
                payload, err = await self.provider.generate_ratings(
                    reviews=req.payload.reviews,
                    batch_id=batch_id,
                )

            # 3. Construcción del payload de respuesta
            if err is not None:
                # El lote completo falló a nivel proveedor (rate limit, timeout, sin clave, etc.)
                reason = (
                    ImputationFailureReason.RATE_LIMITED
                    if err.code == "RATE_LIMITED"
                    else ImputationFailureReason.PROVIDER_ERROR
                )
                failed = [
                    ImputationFailure(
                        review_id=r.review_id,
                        reason=reason,
                        detail=f"[{err.code}] {err.detail}",
                    )
                    for r in req.payload.reviews
                ]
                response_payload = LlmImputationResponsePayload(
                    batch_id=batch_id,
                    provider=self.provider.provider_name,
                    model=self.provider.model,
                    results=[],
                    failed=failed,
                )
            else:
                assert payload is not None
                response_payload = payload.model_copy(
                    update={
                        "provider": payload.provider or self.provider.provider_name,
                        "model": payload.model or self.provider.model,
                    }
                )

            response_msg = LlmImputationResponse(payload=response_payload)
            response_bytes = response_msg.model_dump_json().encode("utf-8")

            # 4. Publicación en llm.responses sobre el exchange llm
            out_message = aio_pika.Message(
                body=response_bytes,
                content_type="application/json",
                correlation_id=correlation_id,
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            )
            if self.exchange is None:
                raise RuntimeError("Exchange no inicializado en el consumidor.")

            await self.exchange.publish(
                out_message,
                routing_key=QUEUE_LLM_RESPONSES,
            )
            logger.info(
                f"Lote {batch_id} publicado en {QUEUE_LLM_RESPONSES}: "
                f"{len(response_payload.results)} exitosos, "
                f"{len(response_payload.failed)} fallidos."
            )

            # 5. Confirmación estricta (ACK) posterior a la publicación exitosa
            await message.ack()
            return True

        except Exception as ex:
            logger.error(
                f"Fallo al procesar o publicar lote {batch_id}: {ex}. Emitiendo NACK con requeue."
            )
            await message.nack(requeue=True)
            raise

    async def run(self) -> None:
        """Bucle principal de consumo asíncrono con control de cancelación."""
        try:
            if not self.is_connected or self.queue is None:
                await self.connect()

            assert self.queue is not None
            self.is_running = True

            if self.ready_event is not None and not self.ready_event.is_set():
                logger.info("Esperando readiness del modelo LLM antes de consumir mensajes...")
                ready_wait = asyncio.create_task(self.ready_event.wait())
                stop_wait = asyncio.create_task(self._stop_event.wait())
                done, pending = await asyncio.wait(
                    {ready_wait, stop_wait},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task_p in pending:
                    task_p.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)
                if self._stop_event.is_set():
                    return

            logger.info(f"Iniciando consumo en cola {QUEUE_LLM_REQUESTS}...")

            sem = asyncio.Semaphore(max(1, self.prefetch_count))
            in_flight: set[asyncio.Task[Any]] = set()

            async def _handle(msg: aio_pika.abc.AbstractIncomingMessage) -> None:
                async with sem:
                    await self.process_message(msg)

            try:
                async with self.queue.iterator() as queue_iter:
                    async for message in queue_iter:
                        if self._stop_event.is_set():
                            break
                        await sem.acquire()
                        sem.release()
                        task = asyncio.create_task(_handle(message))
                        in_flight.add(task)
                        task.add_done_callback(in_flight.discard)
            finally:
                if in_flight:
                    await asyncio.gather(*in_flight, return_exceptions=True)
        except asyncio.CancelledError:
            logger.info("Consumidor cancelado; cerrando ordenadamente...")
            raise
        except Exception as e:
            logger.error(f"Error en bucle de consumo: {e}")
            self.is_connected = False
            self.is_running = False
            raise
        finally:
            self.is_running = False
            await self.close()
