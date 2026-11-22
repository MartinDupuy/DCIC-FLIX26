"""Orquestador asíncrono de imputación semántica con fallback léxico de contingencia."""

import json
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


class LlmImputationOrchestrator:
    """Orquesta la comunicación con llm-service y aplica fallback léxico ante contingencias."""

    def __init__(
        self,
        connection_url: str,
        default_timeout: float = 30.0,
    ) -> None:
        self.connection_url = connection_url
        self.default_timeout = default_timeout
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self.response_queue: aio_pika.abc.AbstractQueue | None = None

    async def connect(self) -> None:
        """Establece conexión con RabbitMQ y obtiene los recursos durables."""
        self.connection = await aio_pika.connect_robust(self.connection_url)
        self.channel = await self.connection.channel()
        # Obtener exchange y cola durables preexistentes sin violar permisos
        self.exchange = await self.channel.get_exchange(EXCHANGE_LLM, ensure=False)
        self.response_queue = await self.channel.get_queue(QUEUE_LLM_RESPONSES, ensure=False)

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
    ) -> list[tuple[str, int, str, str]]:
        """Aplica el clasificador léxico a un conjunto de reseñas."""
        results: list[tuple[str, int, str, str]] = []
        for rev_id, text in reviews_map.items():
            rating, just = classify_sentiment_lexical(text)
            logger.info(
                f"Fallback léxico aplicado a reseña {rev_id} ({reason_desc}): rating={rating}"
            )
            results.append((rev_id, rating, just, "fallback"))
        return results

    async def impute_batch(
        self,
        reviews: list[dict[str, Any]],
        timeout: float | None = None,
    ) -> list[tuple[str, int, str, str]]:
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

        # Asegurar conexión si no está inyectada (en tests o runtime)
        if self.exchange is None or self.response_queue is None:
            try:
                await self.connect()
            except (aio_pika.exceptions.AMQPError, OSError, ConnectionRefusedError) as e:
                logger.warning(
                    f"No se pudo conectar a RabbitMQ para imputación LLM: {e}. "
                    "Aplicando fallback léxico a todo el lote."
                )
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

        # 1. Publicar solicitud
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
            return self._fallback_for_batch(reviews_map, reason_desc="fallo al publicar en broker")

        # 2. Esperar respuesta correlacionada en llm.responses
        start_time = time.time()
        assert self.response_queue is not None

        try:
            async with self.response_queue.iterator() as queue_iter:
                async for message in queue_iter:
                    msg_corr = message.correlation_id
                    try:
                        resp_data = json.loads(message.body.decode("utf-8"))
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        await message.nack(requeue=True)
                        continue

                    msg_batch = resp_data.get("payload", {}).get("batch_id")

                    if msg_corr == correlation_id or msg_batch == batch_id:
                        await message.ack()
                        typed_resp = LlmImputationResponse.model_validate(resp_data)
                        logger.info(
                            f"Respuesta recibida para {batch_id}: "
                            f"{len(typed_resp.payload.results)} exitosos, "
                            f"{len(typed_resp.payload.failed)} fallidos."
                        )

                        results: list[tuple[str, int, str, str]] = []
                        processed_ids: set[str] = set()

                        # Éxitos del LLM
                        for res in typed_resp.payload.results:
                            if 1 <= res.rating <= 5:
                                results.append(
                                    (res.review_id, res.rating, res.justification, "llm")
                                )
                                processed_ids.add(res.review_id)
                            else:
                                # Rating fuera de rango recibido del modelo -> fallback
                                rating, just = classify_sentiment_lexical(
                                    reviews_map.get(res.review_id, "")
                                )
                                results.append((res.review_id, rating, just, "fallback"))
                                processed_ids.add(res.review_id)

                        # Fallos del LLM (RATE_LIMITED, PROVIDER_ERROR, UNPARSEABLE, etc.)
                        for fail in typed_resp.payload.failed:
                            rating, just = classify_sentiment_lexical(
                                reviews_map.get(fail.review_id, "")
                            )
                            results.append((fail.review_id, rating, just, "fallback"))
                            processed_ids.add(fail.review_id)

                        # Reseñas omitidas por el modelo
                        for rev_id in reviews_map:
                            if rev_id not in processed_ids:
                                rating, just = classify_sentiment_lexical(
                                    reviews_map.get(rev_id, "")
                                )
                                results.append((rev_id, rating, just, "fallback"))

                        return results
                    else:
                        # Mensaje perteneciente a otro lote, reencolar
                        await message.nack(requeue=True)

                    if time.time() - start_time > timeout_sec:
                        break

        except (aio_pika.exceptions.AMQPError, OSError, TimeoutError, RuntimeError) as e:
            logger.warning(
                f"Excepción al consumir respuesta de {batch_id}: {e}. Aplicando fallback."
            )

        # Si llegó aquí es porque expiró el timeout o falló el consumo
        logger.warning(
            f"Timeout o error en lote {batch_id} tras {timeout_sec}s. Aplicando fallback léxico."
        )
        return self._fallback_for_batch(reviews_map, reason_desc="timeout de respuesta LLM")
