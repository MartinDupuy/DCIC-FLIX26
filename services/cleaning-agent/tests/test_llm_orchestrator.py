"""Pruebas unitarias para el clasificador léxico y el orquestador LLM (Commit 3)."""

import asyncio
import json
from typing import Any, Self

import aio_pika
import pytest
from flix_common.contracts.llm import (
    ImputationFailure,
    ImputationFailureReason,
    ImputedRating,
    LlmImputationResponse,
    LlmImputationResponsePayload,
)
from flix_common.messaging import QUEUE_LLM_REQUESTS
from llm_orchestrator import LlmImputationOrchestrator
from rules.lexical_fallback import classify_sentiment_lexical


# ---------------------------------------------------------------------------
# 1. Pruebas del Clasificador Léxico con Negaciones
# ---------------------------------------------------------------------------
def test_lexical_classifier_positive_sentiment() -> None:
    text = "Una obra maestra genial y excelente, totalmente recomendada."
    rating, just = classify_sentiment_lexical(text)
    assert rating == 5
    assert "fuertemente positivo" in just


def test_lexical_classifier_moderately_positive() -> None:
    text = "Una buena película entretenida."
    rating, just = classify_sentiment_lexical(text)
    assert rating == 4
    assert "moderadamente positivo" in just


def test_lexical_classifier_neutral_or_empty() -> None:
    # Sin palabras o sin señal afectiva reconocible -> None (FIX-R4)
    text_empty = ""
    rating, just = classify_sentiment_lexical(text_empty)
    assert rating is None
    assert "sin palabras" in just

    text_neutral = "Película estadounidense del año 2010 sobre detectives."
    rating2, just2 = classify_sentiment_lexical(text_neutral)
    assert rating2 is None
    assert "sin señal" in just2

    # Señal explícita balanceada (+1 y -1) -> 3
    text_balanced = "Una película buena pero lenta."
    rating3, just3 = classify_sentiment_lexical(text_balanced)
    assert rating3 == 3
    assert "neutral o equilibrado" in just3


def test_lexical_classifier_negative_sentiment() -> None:
    text = "Pésima película, lenta, aburrida y un desastre absoluto."
    rating, just = classify_sentiment_lexical(text)
    assert rating == 1
    assert "fuertemente negativo" in just


def test_lexical_classifier_negation_inversion() -> None:
    # 'buena' (+1), pero con 'no' antes -> (-1) -> rating 2
    text_negated_pos = "La película no es buena en absoluto."
    rating, just = classify_sentiment_lexical(text_negated_pos)
    assert rating == 2
    assert "moderadamente negativo" in just

    # 'mala' (-1), pero con 'no' antes -> (+1) -> rating 4
    text_negated_neg = "No es mala, se deja ver."
    rating2, just2 = classify_sentiment_lexical(text_negated_neg)
    assert rating2 == 4
    assert "moderadamente positivo" in just2


# ---------------------------------------------------------------------------
# 2. Pruebas del Orquestador Asíncrono con Mocks/Fakes de aio-pika
# ---------------------------------------------------------------------------
class FakeIncomingMessage:
    def __init__(self, body: bytes, correlation_id: str | None = None) -> None:
        self.body = body
        self.correlation_id = correlation_id
        self.acked = False
        self.nacked = False

    async def ack(self) -> None:
        self.acked = True

    async def nack(self, requeue: bool = False) -> None:
        self.nacked = True


class FakeQueueIterator:
    def __init__(self, messages: list[FakeIncomingMessage]) -> None:
        self.messages = messages
        self._iter = iter(self.messages)

    async def __aenter__(self) -> Self:
        self._iter = iter(self.messages)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        pass

    def __aiter__(self) -> "FakeQueueIterator":
        self._iter = iter(self.messages)
        return self

    async def __anext__(self) -> FakeIncomingMessage:
        if not hasattr(self, "_iter") or self._iter is None:
            self._iter = iter(self.messages)
        try:
            return next(self._iter)
        except StopIteration:
            # En aio_pika, una cola vacía se suspende esperando mensajes hasta timeout
            await asyncio.sleep(100)
            raise StopAsyncIteration from None


class FakeQueue:
    def __init__(self, messages: list[FakeIncomingMessage]) -> None:
        self.messages = list(messages)

    def iterator(self) -> FakeQueueIterator:
        return FakeQueueIterator(list(self.messages))

    async def get(self, no_ack: bool = False, fail: bool = False) -> FakeIncomingMessage | None:
        if self.messages:
            return self.messages.pop(0)
        return None


class FakeExchange:
    def __init__(self) -> None:
        self.published: list[tuple[aio_pika.Message, str]] = []

    async def publish(self, message: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        self.published.append((message, routing_key))


@pytest.fixture
def fake_exchange() -> FakeExchange:
    return FakeExchange()


def test_orchestrator_empty_batch(fake_exchange: FakeExchange) -> None:
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.exchange = fake_exchange  # type: ignore[assignment]
    orch.response_queue = FakeQueue([])  # type: ignore[assignment]

    results = asyncio.run(orch.impute_batch([]))
    assert results == []
    assert len(fake_exchange.published) == 0


def test_orchestrator_success_flow(fake_exchange: FakeExchange) -> None:
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.exchange = fake_exchange  # type: ignore[assignment]

    # Mock response from LLM
    response_payload = LlmImputationResponsePayload(
        batch_id="batch_mock",
        results=[
            ImputedRating(review_id="r1", rating=5, justification="Obra maestra"),
            ImputedRating(review_id="r2", rating=2, justification="Mala película"),
        ],
        failed=[],
    )
    resp_msg = LlmImputationResponse(payload=response_payload)
    fake_msg = FakeIncomingMessage(body=resp_msg.model_dump_json().encode("utf-8"))

    # Configurar la cola para devolver este mensaje (con correlation_id dinámico en el test)
    async def patch_publish(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        fake_msg.correlation_id = msg.correlation_id
        fake_exchange.published.append((msg, routing_key))

    fake_exchange.publish = patch_publish  # type: ignore[assignment]
    orch.response_queue = FakeQueue([fake_msg])  # type: ignore[assignment]

    reviews = [
        {"_id": "r1", "text": "Excelente actuación", "movie_title": "Film 1"},
        {"_id": "r2", "text": "Pésima actuación", "movie_title": "Film 1"},
    ]

    results = asyncio.run(orch.impute_batch(reviews, timeout=2.0))
    assert len(results) == 2
    assert results[0] == ("r1", 5, "Obra maestra", "llm")
    assert results[1] == ("r2", 2, "Mala película", "llm")
    assert fake_msg.acked is True
    assert fake_exchange.published[0][1] == QUEUE_LLM_REQUESTS


def test_orchestrator_partial_failure_applies_fallback(fake_exchange: FakeExchange) -> None:
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.exchange = fake_exchange  # type: ignore[assignment]

    # r1 tuvo éxito, r2 falló por rate limit del LLM
    response_payload = LlmImputationResponsePayload(
        batch_id="batch_mock_part",
        results=[
            ImputedRating(review_id="r1", rating=4, justification="Buena película"),
        ],
        failed=[
            ImputationFailure(
                review_id="r2",
                reason=ImputationFailureReason.RATE_LIMITED,
                detail="Cuota excedida",
            )
        ],
    )
    resp_msg = LlmImputationResponse(payload=response_payload)
    fake_msg = FakeIncomingMessage(body=resp_msg.model_dump_json().encode("utf-8"))

    async def patch_publish(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        fake_msg.correlation_id = msg.correlation_id
        fake_exchange.published.append((msg, routing_key))

    fake_exchange.publish = patch_publish  # type: ignore[assignment]
    orch.response_queue = FakeQueue([fake_msg])  # type: ignore[assignment]

    reviews = [
        {"_id": "r1", "text": "Buena película", "movie_title": "Film A"},
        {"_id": "r2", "text": "Pésima, una completa basura", "movie_title": "Film A"},
    ]

    results = asyncio.run(orch.impute_batch(reviews, timeout=2.0))
    assert len(results) == 2
    assert results[0] == ("r1", 4, "Buena película", "llm")
    # r2 debe haber sido rescatada por el fallback léxico
    assert results[1][0] == "r2"
    assert results[1][1] == 1  # 'Pésima, basura' -> 1
    assert results[1][3] == "fallback"


def test_orchestrator_timeout_falls_back_all(fake_exchange: FakeExchange) -> None:
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.exchange = fake_exchange  # type: ignore[assignment]
    # Cola vacía para simular timeout
    orch.response_queue = FakeQueue([])  # type: ignore[assignment]

    reviews = [
        {"_id": "r_timeout_1", "text": "Excelente obra maestra genial"},
        {"_id": "r_timeout_2", "text": "Muy aburrida y lenta"},
    ]

    results = asyncio.run(orch.impute_batch(reviews, timeout=0.01))
    assert len(results) == 2
    assert results[0][0] == "r_timeout_1"
    assert results[0][1] == 5
    assert results[0][3] == "fallback"

    assert results[1][0] == "r_timeout_2"
    assert results[1][1] == 1
    assert results[1][3] == "fallback"


def test_orchestrator_drain_response_queue() -> None:
    """Verifica que drain_response_queue vacíe los mensajes acumulados haciendo ACK."""
    m1 = FakeIncomingMessage(b"old_1")
    m2 = FakeIncomingMessage(b"old_2")
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.response_queue = FakeQueue([m1, m2])  # type: ignore[assignment]

    drained = asyncio.run(orch.drain_response_queue())
    assert drained == 2
    assert m1.acked is True
    assert m2.acked is True


def test_orchestrator_discards_orphan_and_malformed_messages(fake_exchange: FakeExchange) -> None:
    """Verifica que mensajes huérfanos o corruptos sean descartados con ACK (FIX-R2)."""
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.exchange = fake_exchange  # type: ignore[assignment]

    # 1. Mensaje corrupto
    bad_msg = FakeIncomingMessage(b"not json at all", correlation_id="bad_corr")

    # 2. Mensaje de otra corrida
    orphan_msg = FakeIncomingMessage(
        json.dumps({"payload": {"batch_id": "other_batch"}}).encode("utf-8"),
        correlation_id="corr_other",
    )

    # 3. Mensaje esperado
    valid_payload = LlmImputationResponsePayload(
        batch_id="valid_batch",
        results=[ImputedRating(review_id="r1", rating=5, justification="Muy buena")],
        failed=[],
    )
    valid_resp = LlmImputationResponse(payload=valid_payload)
    valid_msg = FakeIncomingMessage(valid_resp.model_dump_json().encode("utf-8"))

    async def patch_publish(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        valid_msg.correlation_id = msg.correlation_id
        fake_exchange.published.append((msg, routing_key))

    fake_exchange.publish = patch_publish  # type: ignore[assignment]
    orch.response_queue = FakeQueue([bad_msg, orphan_msg, valid_msg])  # type: ignore[assignment]

    reviews = [{"_id": "r1", "text": "Buena película", "movie_title": "Film"}]
    results = asyncio.run(orch.impute_batch(reviews, timeout=2.0))

    assert len(results) == 1
    assert results[0] == ("r1", 5, "Muy buena", "llm")
    # Los mensajes previos deben haber sido descartados con ACK (no con nack requeue)
    assert bad_msg.acked is True
    assert orphan_msg.acked is True
    assert valid_msg.acked is True


def test_orchestrator_circuit_breaker_on_consecutive_timeouts(
    fake_exchange: FakeExchange,
) -> None:
    """Verifica que tras 2 timeouts el circuit breaker se abra y corte el envío (FIX-R3)."""
    orch = LlmImputationOrchestrator(
        connection_url="amqp://test",
        default_timeout=0.01,
        max_failures=2,
    )
    orch.exchange = fake_exchange  # type: ignore[assignment]
    orch.response_queue = FakeQueue([])  # type: ignore[assignment]

    reviews = [{"_id": "r1", "text": "Excelente"}]

    # Intento 1: timeout
    res1 = asyncio.run(orch.impute_batch(reviews))
    assert res1[0][3] == "fallback"
    assert orch.consecutive_failures == 1
    assert orch.circuit_open is False
    assert len(fake_exchange.published) == 1

    # Intento 2: timeout -> se abre el circuit breaker
    res2 = asyncio.run(orch.impute_batch(reviews))
    assert res2[0][3] == "fallback"
    assert orch.consecutive_failures == 2
    assert orch.circuit_open is True
    assert len(fake_exchange.published) == 2

    # Intento 3: circuito abierto, no publica en el exchange y responde fallback inmediato
    res3 = asyncio.run(orch.impute_batch(reviews))
    assert res3[0][3] == "fallback"
    # No se añadió una 3ra publicación
    assert len(fake_exchange.published) == 2


def test_orchestrator_circuit_breaker_on_missing_api_key(fake_exchange: FakeExchange) -> None:
    """Verifica que ante un fallo de MISSING_API_KEY el circuito se abra de inmediato (FIX-R3)."""
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.exchange = fake_exchange  # type: ignore[assignment]

    response_payload = LlmImputationResponsePayload(
        batch_id="batch_no_key",
        results=[],
        failed=[
            ImputationFailure(
                review_id="r1",
                reason=ImputationFailureReason.PROVIDER_ERROR,
                detail="[MISSING_API_KEY] Clave GEMINI_API_KEY no configurada",
            )
        ],
    )
    resp_msg = LlmImputationResponse(payload=response_payload)
    fake_msg = FakeIncomingMessage(body=resp_msg.model_dump_json().encode("utf-8"))

    async def patch_publish(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        fake_msg.correlation_id = msg.correlation_id
        fake_exchange.published.append((msg, routing_key))

    fake_exchange.publish = patch_publish  # type: ignore[assignment]
    orch.response_queue = FakeQueue([fake_msg])  # type: ignore[assignment]

    reviews = [{"_id": "r1", "text": "Buena peli"}]
    res = asyncio.run(orch.impute_batch(reviews, timeout=2.0))

    assert len(res) == 1
    assert res[0][3] == "fallback"
    assert orch.circuit_open is True
    assert "MISSING_API_KEY" in orch.circuit_open_reason


def test_orchestrator_circuit_breaker_on_invalid_key_or_model_not_found(
    fake_exchange: FakeExchange,
) -> None:
    """Verifica que INVALID_API_KEY y MODEL_NOT_FOUND abran el circuit breaker de inmediato (M2)."""
    orch = LlmImputationOrchestrator(connection_url="amqp://test")
    orch.exchange = fake_exchange  # type: ignore[assignment]

    response_payload = LlmImputationResponsePayload(
        batch_id="batch_bad_model",
        results=[],
        failed=[
            ImputationFailure(
                review_id="r1",
                reason=ImputationFailureReason.PROVIDER_ERROR,
                detail="[MODEL_NOT_FOUND] Modelo 'non-existent' no encontrado en Gemini API",
            )
        ],
    )
    resp_msg = LlmImputationResponse(payload=response_payload)
    fake_msg = FakeIncomingMessage(body=resp_msg.model_dump_json().encode("utf-8"))

    async def patch_publish(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        fake_msg.correlation_id = msg.correlation_id
        fake_exchange.published.append((msg, routing_key))

    fake_exchange.publish = patch_publish  # type: ignore[assignment]
    orch.response_queue = FakeQueue([fake_msg])  # type: ignore[assignment]

    reviews = [{"_id": "r1", "text": "Buena peli"}]
    res = asyncio.run(orch.impute_batch(reviews, timeout=2.0))

    assert len(res) == 1
    assert res[0][3] == "fallback"
    assert orch.circuit_open is True
    assert "MODEL_NOT_FOUND" in orch.circuit_open_reason


class AsyncStreamQueue:
    """Cola asíncrona falsa cuyo iterator() espera mensajes dinámicos hasta que se cancele."""

    def __init__(self) -> None:
        self._items: asyncio.Queue[FakeIncomingMessage] = asyncio.Queue()

    async def put(self, msg: FakeIncomingMessage) -> None:
        await self._items.put(msg)

    def iterator(self) -> Any:
        items = self._items

        class _AsyncIterCtx:
            async def __aenter__(self) -> Self:
                return self

            async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
                return None

            def __aiter__(self) -> Self:
                return self

            async def __anext__(self) -> FakeIncomingMessage:
                return await items.get()

        return _AsyncIterCtx()


def test_orchestrator_impute_batches_out_of_order_correlation(
    fake_exchange: FakeExchange,
) -> None:
    """Verifica correlación exacta cuando las respuestas llegan desordenadas en paralelo."""
    orch = LlmImputationOrchestrator(connection_url="amqp://test", max_concurrency=3)
    orch.exchange = fake_exchange  # type: ignore[assignment]
    stream_queue = AsyncStreamQueue()
    orch.response_queue = stream_queue  # type: ignore[assignment]

    async def run_test() -> list[list[tuple[str, int | None, str, str]]]:
        async def patch_publish(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
            fake_exchange.published.append((msg, routing_key))
            body = json.loads(msg.body.decode("utf-8"))
            batch_id = body["payload"]["batch_id"]
            rev = body["payload"]["reviews"][0]
            rid = rev["review_id"]
            idx = int(rid.replace("r", ""))
            rating = 5 - idx
            delay = (3 - idx) * 0.02

            async def delayed_reply() -> None:
                await asyncio.sleep(delay)
                resp_payload = LlmImputationResponsePayload(
                    batch_id=batch_id,
                    results=[ImputedRating(review_id=rid, rating=rating, justification=f"J-{rid}")],
                    failed=[],
                )
                resp_msg = LlmImputationResponse(payload=resp_payload)
                fake_msg = FakeIncomingMessage(
                    body=resp_msg.model_dump_json().encode("utf-8"),
                    correlation_id=msg.correlation_id,
                )
                await stream_queue.put(fake_msg)

            asyncio.create_task(delayed_reply())

        fake_exchange.publish = patch_publish  # type: ignore[assignment]
        batches = [
            [{"_id": "r0", "text": "Excelente"}],
            [{"_id": "r1", "text": "Normal"}],
            [{"_id": "r2", "text": "Mala"}],
        ]
        return await orch.impute_batches(batches, concurrency=3, timeout=2.0)

    results = asyncio.run(run_test())
    assert len(results) == 3
    assert results[0] == [("r0", 5, "J-r0", "llm")]
    assert results[1] == [("r1", 4, "J-r1", "llm")]
    assert results[2] == [("r2", 3, "J-r2", "llm")]
    assert orch.circuit_open is False


def test_orchestrator_impute_batches_consecutive_timeouts_cut_and_cancel(
    fake_exchange: FakeExchange,
) -> None:
    """Dos timeouts consecutivos en orden de envío abren el circuito y cancelan pendientes."""
    orch = LlmImputationOrchestrator(connection_url="amqp://test", max_concurrency=3)
    orch.exchange = fake_exchange  # type: ignore[assignment]
    orch.response_queue = AsyncStreamQueue()  # type: ignore[assignment]

    batches = [
        [{"_id": f"r{i}", "text": "Una película entretenida"}]
        for i in range(5)
    ]
    results = asyncio.run(orch.impute_batches(batches, concurrency=3, timeout=0.06))

    assert len(results) == 5
    for idx, batch_res in enumerate(results):
        assert batch_res[0][0] == f"r{idx}"
        assert batch_res[0][3] == "fallback"
    assert orch.circuit_open is True
    assert orch.consecutive_failures == 2
    # Con concurrencia=3 y timeout en los 2 primeros lotes, los lotes 3 y 4 no deben publicarse
    assert len(fake_exchange.published) <= 3


def test_orchestrator_impute_batches_fatal_error_opens_circuit_immediately(
    fake_exchange: FakeExchange,
) -> None:
    """Un error fatal de API key abre el circuito y evita publicar los lotes restantes."""
    orch = LlmImputationOrchestrator(connection_url="amqp://test", max_concurrency=2)
    orch.exchange = fake_exchange  # type: ignore[assignment]
    stream_queue = AsyncStreamQueue()
    orch.response_queue = stream_queue  # type: ignore[assignment]

    async def run_test() -> list[list[tuple[str, int | None, str, str]]]:
        async def patch_publish(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
            fake_exchange.published.append((msg, routing_key))
            if len(fake_exchange.published) == 1:
                body = json.loads(msg.body.decode("utf-8"))
                batch_id = body["payload"]["batch_id"]
                resp_payload = LlmImputationResponsePayload(
                    batch_id=batch_id,
                    results=[],
                    failed=[
                        ImputationFailure(
                            review_id="r0",
                            reason=ImputationFailureReason.PROVIDER_ERROR,
                            detail="[INVALID_API_KEY] Clave inválida",
                        )
                    ],
                )
                resp_msg = LlmImputationResponse(payload=resp_payload)
                fake_msg = FakeIncomingMessage(
                    body=resp_msg.model_dump_json().encode("utf-8"),
                    correlation_id=msg.correlation_id,
                )
                await stream_queue.put(fake_msg)

        fake_exchange.publish = patch_publish  # type: ignore[assignment]
        batches = [
            [{"_id": f"r{i}", "text": "Buena película"}]
            for i in range(4)
        ]
        return await orch.impute_batches(batches, concurrency=2, timeout=0.5)

    results = asyncio.run(run_test())
    assert len(results) == 4
    assert all(batch_res[0][3] == "fallback" for batch_res in results)
    assert orch.circuit_open is True
    assert "INVALID_API_KEY" in orch.circuit_open_reason
    assert len(fake_exchange.published) <= 2


def test_orchestrator_tracks_provider_model_and_enforces_budget(
    fake_exchange: FakeExchange,
) -> None:
    """Captura provider/model de la respuesta y aplica fallback si vence el presupuesto."""
    orch = LlmImputationOrchestrator(
        connection_url="amqp://test",
        max_concurrency=2,
        total_budget_sec=0.0,
    )
    orch.exchange = fake_exchange  # type: ignore[assignment]
    orch.response_queue = AsyncStreamQueue()  # type: ignore[assignment]

    batches = [[{"_id": "r0", "text": "Buena peli"}], [{"_id": "r1", "text": "Mala peli"}]]
    results = asyncio.run(orch.impute_batches(batches, concurrency=2, timeout=0.5))

    assert len(results) == 2
    assert all(b[0][3] == "fallback" for b in results)
    assert orch.circuit_open is True
    assert "presupuesto global" in orch.circuit_open_reason

    # Verificar captura de provider/model en respuesta exitosa
    orch2 = LlmImputationOrchestrator(connection_url="amqp://test")
    orch2.exchange = fake_exchange  # type: ignore[assignment]
    resp_payload = LlmImputationResponsePayload(
        batch_id="batch_prov",
        provider="ollama",
        model="qwen2.5:1.5b",
        results=[ImputedRating(review_id="r0", rating=4, justification="Buena")],
        failed=[],
    )
    resp_msg = LlmImputationResponse(payload=resp_payload)
    fake_msg = FakeIncomingMessage(body=resp_msg.model_dump_json().encode("utf-8"))

    async def patch_pub(msg: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        fake_msg.correlation_id = msg.correlation_id

    fake_exchange.publish = patch_pub  # type: ignore[assignment]
    orch2.response_queue = FakeQueue([fake_msg])  # type: ignore[assignment]
    res_ok = asyncio.run(orch2.impute_batch([{"_id": "r0", "text": "Buena peli"}], timeout=1.0))
    assert res_ok[0][3] == "llm"
    assert orch2.last_provider == "ollama"
    assert orch2.last_model == "qwen2.5:1.5b"
