"""Pruebas unitarias para el consumidor asíncrono aio-pika de llm-service."""

import asyncio
import json
from typing import Any
from unittest.mock import AsyncMock

import aio_pika
import pytest
from consumer import LlmConsumer
from flix_common.contracts.llm import (
    ImputationFailureReason,
    ImputedRating,
    LlmBatchError,
    LlmImputationRequest,
    LlmImputationRequestPayload,
    LlmImputationResponse,
    LlmImputationResponsePayload,
    ReviewForImputation,
)
from flix_common.messaging import QUEUE_LLM_RESPONSES
from provider import GeminiProvider


class FakeIncomingMessage:
    """Fake liviano de aio_pika.abc.AbstractIncomingMessage para tests unitarios."""

    def __init__(self, body: bytes, correlation_id: str | None = "test-corr-456") -> None:
        self.body = body
        self.correlation_id = correlation_id
        self.acked = False
        self.rejected = False
        self.reject_requeue: bool | None = None
        self.nacked = False
        self.nack_requeue: bool | None = None

    async def ack(self) -> None:
        self.acked = True

    async def reject(self, requeue: bool = False) -> None:
        self.rejected = True
        self.reject_requeue = requeue

    async def nack(self, requeue: bool = False) -> None:
        self.nacked = True
        self.nack_requeue = requeue


class FakeExchange:
    """Fake liviano de aio_pika.abc.AbstractExchange."""

    def __init__(self, fail_on_publish: bool = False) -> None:
        self.published_messages: list[tuple[aio_pika.Message, str]] = []
        self.fail_on_publish = fail_on_publish

    async def publish(self, message: aio_pika.Message, routing_key: str, **kwargs: Any) -> None:
        if self.fail_on_publish:
            raise RuntimeError("Simulated broker publish failure")
        self.published_messages.append((message, routing_key))


@pytest.fixture
def mock_provider() -> GeminiProvider:
    provider = GeminiProvider(api_key="test_key")
    provider.generate_ratings = AsyncMock()  # type: ignore[method-assign]
    return provider


def test_consumer_success_flow(mock_provider: GeminiProvider) -> None:
    # 1. Preparar solicitud válida
    req_payload = LlmImputationRequestPayload(
        batch_id="batch_001",
        reviews=[
            ReviewForImputation(review_id="r1", review_text="Gran actuación", movie_title="Film 1"),
        ],
    )
    req_msg = LlmImputationRequest(payload=req_payload)
    incoming = FakeIncomingMessage(
        body=req_msg.model_dump_json().encode("utf-8"), correlation_id="custom-corr-1"
    )

    # 2. Configurar respuesta exitosa del provider
    success_payload = LlmImputationResponsePayload(
        batch_id="batch_001",
        results=[ImputedRating(review_id="r1", rating=5, justification="Elogio enfático")],
        failed=[],
    )
    mock_provider.generate_ratings.return_value = (success_payload, None)  # type: ignore[attr-defined]

    # 3. Inicializar consumidor con fake exchange
    consumer = LlmConsumer(connection_url="amqp://test", provider=mock_provider)
    fake_exchange = FakeExchange()
    consumer.exchange = fake_exchange  # type: ignore[assignment]

    # 4. Procesar mensaje
    processed = asyncio.run(consumer.process_message(incoming))  # type: ignore[arg-type]
    assert processed is True
    assert incoming.acked is True
    assert incoming.rejected is False
    assert incoming.nacked is False

    # 5. Verificar publicación en llm.responses
    assert len(fake_exchange.published_messages) == 1
    published_msg, routing_key = fake_exchange.published_messages[0]
    assert routing_key == QUEUE_LLM_RESPONSES
    assert published_msg.correlation_id == "custom-corr-1"

    out_data = json.loads(published_msg.body.decode("utf-8"))
    out_resp = LlmImputationResponse.model_validate(out_data)
    assert out_resp.payload.batch_id == "batch_001"
    assert len(out_resp.payload.results) == 1
    assert out_resp.payload.results[0].rating == 5


def test_consumer_fallback_to_request_message_id_when_correlation_id_none(
    mock_provider: GeminiProvider,
) -> None:
    req_payload = LlmImputationRequestPayload(
        batch_id="batch_002",
        reviews=[ReviewForImputation(review_id="r2", review_text="Regular")],
    )
    req_msg = LlmImputationRequest(payload=req_payload)
    incoming = FakeIncomingMessage(
        body=req_msg.model_dump_json().encode("utf-8"), correlation_id=None
    )

    success_payload = LlmImputationResponsePayload(
        batch_id="batch_002",
        results=[ImputedRating(review_id="r2", rating=3, justification="Opinión tibia")],
        failed=[],
    )
    mock_provider.generate_ratings.return_value = (success_payload, None)  # type: ignore[attr-defined]

    consumer = LlmConsumer(connection_url="amqp://test", provider=mock_provider)
    fake_exchange = FakeExchange()
    consumer.exchange = fake_exchange  # type: ignore[assignment]

    processed = asyncio.run(consumer.process_message(incoming))  # type: ignore[arg-type]
    assert processed is True
    assert len(fake_exchange.published_messages) == 1
    published_msg, _ = fake_exchange.published_messages[0]
    # Si AMQP correlation_id era None, debe usar req_msg.message_id
    assert published_msg.correlation_id == req_msg.message_id


def test_consumer_provider_error_publishes_all_failed_and_acks(
    mock_provider: GeminiProvider,
) -> None:
    req_payload = LlmImputationRequestPayload(
        batch_id="batch_rate_limit",
        reviews=[
            ReviewForImputation(review_id="r1", review_text="A"),
            ReviewForImputation(review_id="r2", review_text="B"),
        ],
    )
    req_msg = LlmImputationRequest(payload=req_payload)
    incoming = FakeIncomingMessage(
        body=req_msg.model_dump_json().encode("utf-8"), correlation_id="rate-limit-corr"
    )

    batch_err = LlmBatchError(code="RATE_LIMITED", detail="429 quota exceeded", retryable=True)
    mock_provider.generate_ratings.return_value = (None, batch_err)  # type: ignore[attr-defined]

    consumer = LlmConsumer(connection_url="amqp://test", provider=mock_provider)
    fake_exchange = FakeExchange()
    consumer.exchange = fake_exchange  # type: ignore[assignment]

    processed = asyncio.run(consumer.process_message(incoming))  # type: ignore[arg-type]
    assert processed is True
    assert incoming.acked is True

    assert len(fake_exchange.published_messages) == 1
    published_msg, routing_key = fake_exchange.published_messages[0]
    assert routing_key == QUEUE_LLM_RESPONSES
    assert published_msg.correlation_id == "rate-limit-corr"

    out_data = json.loads(published_msg.body.decode("utf-8"))
    out_resp = LlmImputationResponse.model_validate(out_data)
    assert len(out_resp.payload.results) == 0
    assert len(out_resp.payload.failed) == 2
    for f in out_resp.payload.failed:
        assert f.reason == ImputationFailureReason.RATE_LIMITED
        assert "RATE_LIMITED" in f.detail


def test_consumer_missing_key_publishes_provider_error(
    mock_provider: GeminiProvider,
) -> None:
    req_payload = LlmImputationRequestPayload(
        batch_id="batch_no_key",
        reviews=[ReviewForImputation(review_id="r1", review_text="A")],
    )
    req_msg = LlmImputationRequest(payload=req_payload)
    incoming = FakeIncomingMessage(body=req_msg.model_dump_json().encode("utf-8"))

    batch_err = LlmBatchError(code="MISSING_API_KEY", detail="Key not set", retryable=False)
    mock_provider.generate_ratings.return_value = (None, batch_err)  # type: ignore[attr-defined]

    consumer = LlmConsumer(connection_url="amqp://test", provider=mock_provider)
    fake_exchange = FakeExchange()
    consumer.exchange = fake_exchange  # type: ignore[assignment]

    processed = asyncio.run(consumer.process_message(incoming))  # type: ignore[arg-type]
    assert processed is True
    assert incoming.acked is True

    out_data = json.loads(fake_exchange.published_messages[0][0].body.decode("utf-8"))
    out_resp = LlmImputationResponse.model_validate(out_data)
    assert len(out_resp.payload.failed) == 1
    assert out_resp.payload.failed[0].reason == ImputationFailureReason.PROVIDER_ERROR


def test_consumer_malformed_json_rejects_without_requeue(
    mock_provider: GeminiProvider,
) -> None:
    incoming = FakeIncomingMessage(body=b"{not-valid-json---")
    consumer = LlmConsumer(connection_url="amqp://test", provider=mock_provider)
    fake_exchange = FakeExchange()
    consumer.exchange = fake_exchange  # type: ignore[assignment]

    processed = asyncio.run(consumer.process_message(incoming))  # type: ignore[arg-type]
    assert processed is False
    assert incoming.rejected is True
    assert incoming.reject_requeue is False
    assert incoming.acked is False
    assert len(fake_exchange.published_messages) == 0


def test_consumer_schema_violation_rejects_without_requeue(
    mock_provider: GeminiProvider,
) -> None:
    # Mensaje JSON pero no respeta el esquema de LlmImputationRequest
    invalid_data = {"random_key": "some_value"}
    incoming = FakeIncomingMessage(body=json.dumps(invalid_data).encode("utf-8"))

    consumer = LlmConsumer(connection_url="amqp://test", provider=mock_provider)
    fake_exchange = FakeExchange()
    consumer.exchange = fake_exchange  # type: ignore[assignment]

    processed = asyncio.run(consumer.process_message(incoming))  # type: ignore[arg-type]
    assert processed is False
    assert incoming.rejected is True
    assert incoming.reject_requeue is False
    assert incoming.acked is False
    assert len(fake_exchange.published_messages) == 0


def test_consumer_publish_failure_triggers_nack_requeue(
    mock_provider: GeminiProvider,
) -> None:
    req_payload = LlmImputationRequestPayload(
        batch_id="batch_fail_pub",
        reviews=[ReviewForImputation(review_id="r1", review_text="Test")],
    )
    req_msg = LlmImputationRequest(payload=req_payload)
    incoming = FakeIncomingMessage(body=req_msg.model_dump_json().encode("utf-8"))

    success_payload = LlmImputationResponsePayload(
        batch_id="batch_fail_pub",
        results=[ImputedRating(review_id="r1", rating=4, justification="Bueno")],
    )
    mock_provider.generate_ratings.return_value = (success_payload, None)  # type: ignore[attr-defined]

    consumer = LlmConsumer(connection_url="amqp://test", provider=mock_provider)
    failing_exchange = FakeExchange(fail_on_publish=True)
    consumer.exchange = failing_exchange  # type: ignore[assignment]

    with pytest.raises(RuntimeError, match="Simulated broker publish failure"):
        asyncio.run(consumer.process_message(incoming))  # type: ignore[arg-type]

    assert incoming.nacked is True
    assert incoming.nack_requeue is True
    assert incoming.acked is False


@pytest.mark.anyio
async def test_consumer_concurrent_processing_bounds_concurrency_and_preserves_event_id() -> None:
    active = 0
    max_active = 0

    async def fake_generate(reviews: list[ReviewForImputation], batch_id: str) -> tuple[Any, None]:
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.03)
        active -= 1
        return (
            LlmImputationResponsePayload(
                batch_id=batch_id,
                results=[
                    ImputedRating(review_id=r.review_id, rating=4, justification="Sólido")
                    for r in reviews
                ],
            ),
            None,
        )

    provider = GeminiProvider(api_key="test_key", max_concurrency=3)
    provider.generate_ratings = fake_generate  # type: ignore[method-assign]
    consumer = LlmConsumer(connection_url="amqp://test", provider=provider, prefetch_count=3)
    exchange = FakeExchange()
    consumer.exchange = exchange  # type: ignore[assignment]

    messages: list[FakeIncomingMessage] = []
    expected_corrs: dict[str, str] = {}
    for i in range(5):
        req = LlmImputationRequest(
            payload=LlmImputationRequestPayload(
                batch_id=f"batch_{i}",
                reviews=[ReviewForImputation(review_id=f"r_{i}", review_text="Buen film")],
            )
        )
        expected_corrs[f"batch_{i}"] = f"corr_{i}"
        messages.append(
            FakeIncomingMessage(
                body=req.model_dump_json().encode("utf-8"),
                correlation_id=f"corr_{i}",
            )
        )

    class FakeQueueIterator:
        async def __aenter__(self) -> "FakeQueueIterator":
            return self

        async def __aexit__(self, *args: Any) -> None:
            return None

        def __aiter__(self) -> "FakeQueueIterator":
            self._idx = 0
            return self

        async def __anext__(self) -> FakeIncomingMessage:
            if self._idx >= len(messages):
                raise StopAsyncIteration
            msg = messages[self._idx]
            self._idx += 1
            return msg

    class FakeQueue:
        def iterator(self) -> FakeQueueIterator:
            return FakeQueueIterator()

    consumer.is_connected = True
    consumer.queue = FakeQueue()  # type: ignore[assignment]
    consumer.close = AsyncMock()  # type: ignore[method-assign]

    await consumer.run()

    assert 1 < max_active <= 3
    assert all(m.acked for m in messages)
    assert len(exchange.published_messages) == 5
    for pub_msg, routing_key in exchange.published_messages:
        assert routing_key == QUEUE_LLM_RESPONSES
        parsed = LlmImputationResponse.model_validate_json(pub_msg.body.decode("utf-8"))
        assert pub_msg.correlation_id == expected_corrs[parsed.payload.batch_id]
