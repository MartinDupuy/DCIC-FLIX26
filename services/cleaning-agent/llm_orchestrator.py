"""Orquestador asíncrono de imputación semántica con fallback léxico de contingencia."""

import asyncio
import json
import os
import time
import uuid
from typing import Any

import aio_pika
from flix_common.contracts.llm import (
    LlmImputationRequest,
    LlmImputationRequestPayload,
    LlmImputationResponse,
    ReviewForImputation,
)
from flix_common.logger import setup_logger
from flix_common.messaging import (
    EXCHANGE_LLM,
    QUEUE_LLM_REQUESTS,
    QUEUE_LLM_RESPONSES,
)
from rules.lexical_fallback import classify_sentiment_lexical

logger = setup_logger("cleaning-llm-orchestrator")

DEFAULT_LLM_BATCH_TIMEOUT = float(os.getenv("LLM_BATCH_TIMEOUT", "45.0"))
DEFAULT_LLM_MAX_FAILURES = int(os.getenv("LLM_MAX_FAILURES", "2"))


class LlmImputationOrchestrator:
    """Orquesta la comunicación con llm-service y aplica fallback léxico ante contingencias."""

    def __init__(
        self,
        connection_url: str,
        default_timeout: float | None = None,
        max_failures: int | None = None,
    ) -> None:
        self.connection_url = connection_url
        self.default_timeout = (
            default_timeout if default_timeout is not None else DEFAULT_LLM_BATCH_TIMEOUT
        )
        self.max_failures = max_failures if max_failures is not None else DEFAULT_LLM_MAX_FAILURES
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self.response_queue: aio_pika.abc.AbstractQueue | None = None

        # Estado del Circuit Breaker (FIX-R3)
        self.consecutive_failures: int = 0
        self.circuit_open: bool = False
        self.circuit_open_reason: str = ""

    async def connect(self) -> None:
        """Establece conexión con RabbitMQ y obtiene los recursos durables."""
        self.connection = await aio_pika.connect_robust(self.connection_url)
        self.channel = await self.connection.channel()
        # Obtener exchange y cola durables preexistentes sin violar permisos
        self.exchange = await self.channel.get_exchange(EXCHANGE_LLM, ensure=False)
        self.response_queue = await self.channel.get_queue(QUEUE_LLM_RESPONSES, ensure=False)
        # Drenar posibles respuestas residuales de ejecuciones previas (FIX-R2)
        await self.drain_response_queue()

    async def drain_response_queue(self) -> int:
        """Drena mensajes residuales de corridas anteriores en la cola de respuestas."""
        if self.response_queue is None:
            return 0
        drained = 0
        while True:
            try:
                msg = await self.response_queue.get(no_ack=False, fail=False)
                if msg is None:
                    break
                await msg.ack()
                drained += 1
            except Exception:
                break
        if drained > 0:
            logger.info(
                f"Drenados {drained} mensajes residuales de corridas anteriores en "
                f"{QUEUE_LLM_RESPONSES}"
            )
        return drained

    async def close(self) -> None:
        """Cierra ordenadamente los recursos de mensajería."""
        if self.channel and not self.channel.is_closed:
            await self.channel.close()
        if self.connection and not self.connection.is_closed:
            await self.connection.close()

    def _fallback_for_batch(
        self,
        reviews_map: dict[str, str],
        reason_desc: str = "contingencia",
    ) -> list[tuple[str, int | None, str, str]]:
        """Aplica el clasificador léxico a un conjunto de reseñas."""
        results: list[tuple[str, int | None, str, str]] = []
        for rev_id, text in reviews_map.items():
            rating, just = classify_sentiment_lexical(text)
            logger.info(
                f"Fallback léxico aplicado a reseña {rev_id} ({reason_desc}): rating={rating}"
            )
            results.append((rev_id, rating, just, "fallback"))
        return results

    async def _wait_for_response(
        self,
        correlation_id: str,
        batch_id: str,
        timeout_sec: float,
    ) -> dict[str, Any] | None:
        """Espera respuesta correlacionada al lote con timeout garantizado (FIX-R1/R2)."""
        start_time = time.time()
        assert self.response_queue is not None

        async with self.response_queue.iterator() as queue_iter:
            while True:
                elapsed = time.time() - start_time
                remaining = timeout_sec - elapsed
                if remaining <= 0:
                    logger.warning(
                        f"Timeout agotado ({timeout_sec}s) esperando respuesta para {batch_id}"
                    )
                    return None

                try:
                    # Timeout efectivo con asyncio.wait_for sobre anext (FIX-R1)
                    message = await asyncio.wait_for(queue_iter.__anext__(), timeout=remaining)
                except TimeoutError:
                    logger.warning(
                        f"Timeout efectivo ({timeout_sec}s) sin respuesta en cola para {batch_id}"
                    )
                    return None
                except StopAsyncIteration:
                    return None

                msg_corr = getattr(message, "correlation_id", None)
                try:
                    resp_data = json.loads(message.body.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError) as e:
                    # Mensaje malformado: ack con log y descarte (FIX-R2)
                    logger.warning(f"Descartando mensaje malformado en {QUEUE_LLM_RESPONSES}: {e}")
                    await message.ack()
                    continue

                msg_batch = (
                    resp_data.get("payload", {}).get("batch_id")
                    if isinstance(resp_data, dict)
                    else None
                )

                if msg_corr == correlation_id or msg_batch == batch_id:
                    await message.ack()
                    return resp_data
                else:
                    # Mensaje huérfano de otra corrida: ack con log y descarte (FIX-R2)
                    logger.warning(
                        f"Descartando mensaje huérfano/ajeno en {QUEUE_LLM_RESPONSES} "
                        f"(corr={msg_corr}, batch={msg_batch}, esperado={batch_id})"
                    )
                    await message.ack()

    async def impute_batch(
        self,
        reviews: list[dict[str, Any]],
        timeout: float | None = None,
    ) -> list[tuple[str, int | None, str, str]]:
        """Envía un lote de reseñas a llm-service y devuelve calificaciones garantizadas.

        Devuelve:
        list[tuple[review_id, rating, justification, method]]
        donde method es 'llm' si fue inferido por Gemini o 'fallback' si se usó el
        clasificador local.
        """
        if not reviews:
            return []

        timeout_sec = timeout if timeout is not None else self.default_timeout
        reviews_map: dict[str, str] = {
            str(r.get("_id") or r.get("id")): str(r.get("text") or r.get("comment") or "")
            for r in reviews
        }

        # 1. Verificación del Circuit Breaker (FIX-R3)
        if self.circuit_open:
            logger.info(
                f"Circuit breaker activo ({self.circuit_open_reason}). "
                "Aplicando fallback léxico directo sin invocar LLM."
            )
            return self._fallback_for_batch(reviews_map, reason_desc=self.circuit_open_reason)

        # Asegurar conexión si no está inyectada (en tests o runtime)
        if self.exchange is None or self.response_queue is None:
            try:
                await self.connect()
            except (aio_pika.exceptions.AMQPError, OSError, ConnectionRefusedError) as e:
                logger.warning(
                    f"No se pudo conectar a RabbitMQ para imputación LLM: {e}. "
                    "Aplicando fallback léxico a todo el lote."
                )
                self.consecutive_failures += 1
                if self.consecutive_failures >= self.max_failures:
                    self.circuit_open = True
                    self.circuit_open_reason = f"fallo de conexión con broker: {e}"
                return self._fallback_for_batch(reviews_map, reason_desc="sin conexión RabbitMQ")

        batch_id = f"batch_{uuid.uuid4().hex[:8]}"
        correlation_id = f"corr_{uuid.uuid4().hex[:8]}"

        items_for_llm: list[ReviewForImputation] = [
            ReviewForImputation(
                review_id=rev_id,
                review_text=text[:3900] if text else "Sin texto",
                movie_title=r.get("movie_title"),
            )
            for r, (rev_id, text) in zip(reviews, reviews_map.items(), strict=False)
        ]

        req_payload = LlmImputationRequestPayload(
            batch_id=batch_id,
            reviews=items_for_llm,
        )
        req_msg = LlmImputationRequest(payload=req_payload)

        # 2. Publicar solicitud
        out_msg = aio_pika.Message(
            body=req_msg.model_dump_json().encode("utf-8"),
            content_type="application/json",
            correlation_id=correlation_id,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )

        try:
            assert self.exchange is not None
            await self.exchange.publish(out_msg, routing_key=QUEUE_LLM_REQUESTS)
            logger.info(
                f"Lote {batch_id} ({len(items_for_llm)} reseñas) publicado a {QUEUE_LLM_REQUESTS}"
            )
        except (aio_pika.exceptions.AMQPError, OSError, RuntimeError) as e:
            logger.error(
                f"Fallo al publicar lote {batch_id} en {QUEUE_LLM_REQUESTS}: {e}. "
                "Aplicando fallback."
            )
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.max_failures:
                self.circuit_open = True
                self.circuit_open_reason = f"fallo al publicar en broker: {e}"
            return self._fallback_for_batch(reviews_map, reason_desc="fallo al publicar en broker")

        # 3. Esperar respuesta correlacionada con timeout efectivo (FIX-R1)
        resp_data = None
        try:
            resp_data = await self._wait_for_response(
                correlation_id=correlation_id,
                batch_id=batch_id,
                timeout_sec=timeout_sec,
            )
        except (aio_pika.exceptions.AMQPError, OSError, RuntimeError) as e:
            logger.warning(f"Excepción al consumir respuesta de {batch_id}: {e}.")

        if resp_data is None:
            # Fallo por timeout o error en consumo (FIX-R1, FIX-R3)
            self.consecutive_failures += 1
            logger.warning(
                f"Fallo en lote {batch_id} "
                f"(intento {self.consecutive_failures}/{self.max_failures}) tras {timeout_sec}s. "
                "Aplicando fallback léxico."
            )
            if self.consecutive_failures >= self.max_failures:
                self.circuit_open = True
                self.circuit_open_reason = (
                    f"{self.consecutive_failures} timeouts consecutivos esperando llm-service"
                )
                logger.error(f"Circuit breaker ABIERTO para LLM: {self.circuit_open_reason}")
            return self._fallback_for_batch(reviews_map, reason_desc="timeout de respuesta LLM")

        # 4. Procesar respuesta recibida
        typed_resp = LlmImputationResponse.model_validate(resp_data)
        logger.info(
            f"Respuesta recibida para {batch_id}: "
            f"{len(typed_resp.payload.results)} exitosos, "
            f"{len(typed_resp.payload.failed)} fallidos."
        )

        # Detectar error no reintentable (ej. sin clave, clave inválida o modelo inexistente) (M2)
        fatal_error_keywords = (
            "MISSING_API_KEY",
            "INVALID_API_KEY",
            "MODEL_NOT_FOUND",
            "CLIENT_ERROR",
        )
        fatal_failure = next(
            (
                f
                for f in typed_resp.payload.failed
                if any(k in (f.detail or "") for k in fatal_error_keywords)
            ),
            None,
        )
        if fatal_failure:
            self.circuit_open = True
            self.circuit_open_reason = (
                f"error no reintentable del proveedor LLM: {fatal_failure.detail}"
            )
            logger.warning(f"Circuit breaker activado inmediatamente: {self.circuit_open_reason}")
        elif typed_resp.payload.results:
            # Hubo respuestas exitosas: restablecer racha de fallos
            self.consecutive_failures = 0

        results: list[tuple[str, int, str, str]] = []
        processed_ids: set[str] = set()

        # Éxitos del LLM
        for res in typed_resp.payload.results:
            if 1 <= res.rating <= 5:
                results.append((res.review_id, res.rating, res.justification, "llm"))
                processed_ids.add(res.review_id)
            else:
                # Rating fuera de rango recibido del modelo -> fallback
                rating, just = classify_sentiment_lexical(reviews_map.get(res.review_id, ""))
                results.append((res.review_id, rating, just, "fallback"))
                processed_ids.add(res.review_id)

        # Fallos del LLM (RATE_LIMITED, PROVIDER_ERROR, UNPARSEABLE, etc.)
        for fail in typed_resp.payload.failed:
            rating, just = classify_sentiment_lexical(reviews_map.get(fail.review_id, ""))
            results.append((fail.review_id, rating, just, "fallback"))
            processed_ids.add(fail.review_id)

        # Reseñas omitidas por el modelo
        for rev_id in reviews_map:
            if rev_id not in processed_ids:
                rating, just = classify_sentiment_lexical(reviews_map.get(rev_id, ""))
                results.append((rev_id, rating, just, "fallback"))

        return results
