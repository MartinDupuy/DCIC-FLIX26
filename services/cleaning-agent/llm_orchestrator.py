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

DEFAULT_LLM_BATCH_TIMEOUT = float(os.getenv("LLM_BATCH_TIMEOUT", "120.0"))
DEFAULT_LLM_TOTAL_BUDGET_SEC = float(os.getenv("LLM_TOTAL_BUDGET_SEC", "900.0"))
DEFAULT_LLM_MAX_FAILURES = int(os.getenv("LLM_MAX_FAILURES", "2"))
DEFAULT_LLM_CONCURRENCY = max(1, int(os.getenv("LLM_CONCURRENCY", "4")))


class LlmImputationOrchestrator:
    """Orquesta la comunicación con llm-service y aplica fallback léxico ante contingencias."""

    def __init__(
        self,
        connection_url: str,
        default_timeout: float | None = None,
        max_failures: int | None = None,
        max_concurrency: int | None = None,
        total_budget_sec: float | None = None,
    ) -> None:
        self.connection_url = connection_url
        self.default_timeout = (
            default_timeout if default_timeout is not None else DEFAULT_LLM_BATCH_TIMEOUT
        )
        self.max_failures = max_failures if max_failures is not None else DEFAULT_LLM_MAX_FAILURES
        self.max_concurrency = (
            max(1, max_concurrency) if max_concurrency is not None else DEFAULT_LLM_CONCURRENCY
        )
        self.total_budget_sec = (
            total_budget_sec if total_budget_sec is not None else DEFAULT_LLM_TOTAL_BUDGET_SEC
        )
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self.response_queue: aio_pika.abc.AbstractQueue | None = None

        # Estado del Circuit Breaker (FIX-R3)
        self.consecutive_failures: int = 0
        self.circuit_open: bool = False
        self.circuit_open_reason: str = ""
        self.last_provider: str | None = None
        self.last_model: str | None = None
        self._pending_futures: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._dispatcher_task: asyncio.Task[None] | None = None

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
        if typed_resp.payload.provider:
            self.last_provider = typed_resp.payload.provider
        if typed_resp.payload.model:
            self.last_model = typed_resp.payload.model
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
            "MODEL_NOT_READY",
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

    async def _run_response_dispatcher(self) -> None:
        """Despacha respuestas de llm.responses a lotes concurrentes por correlation/batch."""
        assert self.response_queue is not None
        async with self.response_queue.iterator() as queue_iter:
            async for message in queue_iter:
                msg_corr = getattr(message, "correlation_id", None)
                try:
                    resp_data = json.loads(message.body.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError) as e:
                    logger.warning(f"Descartando mensaje malformado en {QUEUE_LLM_RESPONSES}: {e}")
                    await message.ack()
                    continue

                msg_batch = (
                    resp_data.get("payload", {}).get("batch_id")
                    if isinstance(resp_data, dict)
                    else None
                )
                fut = None
                if msg_corr and msg_corr in self._pending_futures:
                    fut = self._pending_futures.pop(msg_corr)
                elif msg_batch and msg_batch in self._pending_futures:
                    fut = self._pending_futures.pop(msg_batch)

                await message.ack()
                if fut is not None and not fut.done():
                    fut.set_result(resp_data)
                elif fut is None:
                    logger.warning(
                        f"Descartando mensaje huérfano/ajeno en {QUEUE_LLM_RESPONSES} "
                        f"(corr={msg_corr}, batch={msg_batch})"
                    )

    async def _wait_for_dispatched_response(
        self,
        correlation_id: str,
        batch_id: str,
        timeout_sec: float,
    ) -> dict[str, Any] | None:
        """Espera respuesta vía el despachador único compartido para lotes en paralelo."""
        if self._dispatcher_task is None or self._dispatcher_task.done():
            self._dispatcher_task = asyncio.create_task(self._run_response_dispatcher())

        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending_futures[correlation_id] = fut
        self._pending_futures[batch_id] = fut
        try:
            return await asyncio.wait_for(fut, timeout=timeout_sec)
        except TimeoutError:
            logger.warning(
                f"Timeout efectivo ({timeout_sec}s) sin respuesta en cola para {batch_id}"
            )
            return None
        finally:
            self._pending_futures.pop(correlation_id, None)
            self._pending_futures.pop(batch_id, None)

    async def _stop_dispatcher(self) -> None:
        if self._dispatcher_task is not None and not self._dispatcher_task.done():
            self._dispatcher_task.cancel()
            await asyncio.gather(self._dispatcher_task, return_exceptions=True)
        self._dispatcher_task = None
        self._pending_futures.clear()

    async def _execute_single_batch_concurrent(
        self,
        reviews: list[dict[str, Any]],
        timeout_sec: float,
    ) -> tuple[str, list[tuple[str, int | None, str, str]], str | None]:
        """Ejecuta un lote individual en paralelo sin mutar el circuit breaker."""
        reviews_map: dict[str, str] = {
            str(r.get("_id") or r.get("id")): str(r.get("text") or r.get("comment") or "")
            for r in reviews
        }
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
        req_msg = LlmImputationRequest(
            payload=LlmImputationRequestPayload(batch_id=batch_id, reviews=items_for_llm)
        )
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
            return (
                "timeout",
                self._fallback_for_batch(reviews_map, reason_desc="fallo al publicar en broker"),
                f"fallo al publicar en broker: {e}",
            )

        resp_data = None
        try:
            resp_data = await self._wait_for_dispatched_response(
                correlation_id=correlation_id,
                batch_id=batch_id,
                timeout_sec=timeout_sec,
            )
        except (aio_pika.exceptions.AMQPError, OSError, RuntimeError) as e:
            logger.warning(f"Excepción al consumir respuesta de {batch_id}: {e}.")

        if resp_data is None:
            return (
                "timeout",
                self._fallback_for_batch(reviews_map, reason_desc="timeout de respuesta LLM"),
                f"timeout esperando llm-service en {batch_id}",
            )

        typed_resp = LlmImputationResponse.model_validate(resp_data)
        if typed_resp.payload.provider:
            self.last_provider = typed_resp.payload.provider
        if typed_resp.payload.model:
            self.last_model = typed_resp.payload.model
        logger.info(
            f"Respuesta recibida para {batch_id}: "
            f"{len(typed_resp.payload.results)} exitosos, "
            f"{len(typed_resp.payload.failed)} fallidos."
        )

        fatal_error_keywords = (
            "MISSING_API_KEY",
            "INVALID_API_KEY",
            "MODEL_NOT_FOUND",
            "MODEL_NOT_READY",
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

        results: list[tuple[str, int | None, str, str]] = []
        processed_ids: set[str] = set()
        for res in typed_resp.payload.results:
            if 1 <= res.rating <= 5:
                results.append((res.review_id, res.rating, res.justification, "llm"))
            else:
                rating, just = classify_sentiment_lexical(reviews_map.get(res.review_id, ""))
                results.append((res.review_id, rating, just, "fallback"))
            processed_ids.add(res.review_id)

        for fail in typed_resp.payload.failed:
            rating, just = classify_sentiment_lexical(reviews_map.get(fail.review_id, ""))
            results.append((fail.review_id, rating, just, "fallback"))
            processed_ids.add(fail.review_id)

        for rev_id in reviews_map:
            if rev_id not in processed_ids:
                rating, just = classify_sentiment_lexical(reviews_map.get(rev_id, ""))
                results.append((rev_id, rating, just, "fallback"))

        if fatal_failure:
            return (
                "fatal",
                results,
                f"error no reintentable del proveedor LLM: {fatal_failure.detail}",
            )
        return ("ok", results, None)

    async def impute_batches(
        self,
        batches: list[list[dict[str, Any]]],
        concurrency: int | None = None,
        timeout: float | None = None,
    ) -> list[list[tuple[str, int | None, str, str]]]:
        """Procesa múltiples lotes en paralelo con corte consistente en orden de envío (AL-2)."""
        if not batches:
            return []

        max_conc = max(1, concurrency if concurrency is not None else self.max_concurrency)
        timeout_sec = timeout if timeout is not None else self.default_timeout
        budget_sec = self.total_budget_sec
        started_at = time.monotonic()

        if self.circuit_open:
            return [await self.impute_batch(b, timeout=timeout_sec) for b in batches]

        if self.exchange is None or self.response_queue is None:
            try:
                await self.connect()
            except (aio_pika.exceptions.AMQPError, OSError, ConnectionRefusedError) as e:
                logger.warning(f"No se pudo conectar a RabbitMQ para imputación concurrente: {e}.")
                self.circuit_open = True
                self.circuit_open_reason = f"fallo de conexión con broker: {e}"
                return [
                    self._fallback_for_batch(
                        {
                            str(r.get("_id") or r.get("id")): str(
                                r.get("text") or r.get("comment") or ""
                            )
                            for r in b
                        },
                        reason_desc="sin conexión RabbitMQ",
                    )
                    for b in batches
                ]

        if max_conc == 1:
            return [await self.impute_batch(b, timeout=timeout_sec) for b in batches]

        outcomes: dict[
            int, tuple[str, list[tuple[str, int | None, str, str]], str | None]
        ] = {}
        tasks: dict[
            int, asyncio.Task[tuple[str, list[tuple[str, int | None, str, str]], str | None]]
        ] = {}
        next_to_launch = 0
        next_to_commit = 0

        try:
            while next_to_commit < len(batches):
                if not self.circuit_open and (time.monotonic() - started_at) >= budget_sec:
                    self.circuit_open = True
                    self.circuit_open_reason = (
                        f"presupuesto global de imputación agotado ({budget_sec:.0f}s)"
                    )
                    logger.warning(f"Circuit breaker por presupuesto: {self.circuit_open_reason}")

                while (
                    not self.circuit_open
                    and next_to_launch < len(batches)
                    and len(tasks) < max_conc
                ):
                    idx = next_to_launch
                    next_to_launch += 1
                    tasks[idx] = asyncio.create_task(
                        self._execute_single_batch_concurrent(batches[idx], timeout_sec)
                    )

                if self.circuit_open:
                    for t in tasks.values():
                        if not t.done():
                            t.cancel()
                    if tasks:
                        await asyncio.gather(*tasks.values(), return_exceptions=True)
                    tasks.clear()
                    while next_to_commit < len(batches):
                        if next_to_commit not in outcomes:
                            rmap = {
                                str(r.get("_id") or r.get("id")): str(
                                    r.get("text") or r.get("comment") or ""
                                )
                                for r in batches[next_to_commit]
                            }
                            outcomes[next_to_commit] = (
                                "fallback",
                                self._fallback_for_batch(
                                    rmap, reason_desc=self.circuit_open_reason
                                ),
                                None,
                            )
                        next_to_commit += 1
                    break

                if tasks:
                    done, _ = await asyncio.wait(
                        tasks.values(), return_when=asyncio.FIRST_COMPLETED
                    )
                    completed_indices = [idx for idx, t in tasks.items() if t in done]
                    for idx in completed_indices:
                        t = tasks.pop(idx)
                        try:
                            outcomes[idx] = t.result()
                        except Exception as ex:
                            rmap = {
                                str(r.get("_id") or r.get("id")): str(
                                    r.get("text") or r.get("comment") or ""
                                )
                                for r in batches[idx]
                            }
                            outcomes[idx] = (
                                "timeout",
                                self._fallback_for_batch(rmap, reason_desc=str(ex)),
                                str(ex),
                            )

                while next_to_commit in outcomes:
                    kind, _, detail = outcomes[next_to_commit]
                    if kind == "fatal":
                        self.circuit_open = True
                        self.circuit_open_reason = detail or "error fatal del proveedor LLM"
                        logger.warning(
                            f"Circuit breaker activado inmediatamente: {self.circuit_open_reason}"
                        )
                        next_to_commit += 1
                        break
                    if kind == "timeout":
                        self.consecutive_failures += 1
                        if self.consecutive_failures >= self.max_failures:
                            self.circuit_open = True
                            self.circuit_open_reason = (
                                f"{self.consecutive_failures} timeouts consecutivos "
                                "esperando llm-service"
                            )
                            logger.error(
                                f"Circuit breaker ABIERTO para LLM: {self.circuit_open_reason}"
                            )
                            next_to_commit += 1
                            break
                    elif kind == "ok":
                        self.consecutive_failures = 0
                    next_to_commit += 1
        finally:
            await self._stop_dispatcher()

        return [outcomes[i][1] for i in range(len(batches))]
