"""Pruebas unitarias para el clasificador léxico y el orquestador LLM (Commit 3)."""

import asyncio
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
    text_empty = ""
    rating, _just = classify_sentiment_lexical(text_empty)
    assert rating == 3

    text_neutral = "Película estadounidense del año 2010 sobre detectives."
    rating2, _ = classify_sentiment_lexical(text_neutral)
    assert rating2 == 3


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

    async def __aenter__(self) -> Self:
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
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration from None


class FakeQueue:
    def __init__(self, messages: list[FakeIncomingMessage]) -> None:
        self.messages = messages

    def iterator(self) -> FakeQueueIterator:
        return FakeQueueIterator(self.messages)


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
