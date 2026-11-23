import asyncio
import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from bson import ObjectId
from consumer import (
    InteractionConsumer,
    get_retry_count,
    persist_interaction_document,
)
from flix_common.contracts.interaction import UserInteraction, UserInteractionPayload
from pymongo.errors import PyMongoError


class FakeIncomingMessage:
    """Fake liviano de aio_pika.abc.AbstractIncomingMessage."""

    def __init__(
        self,
        body: bytes,
        headers: dict | None = None,
        content_type: str = "application/json",
    ):
        self.body = body
        self.headers = headers or {}
        self.content_type = content_type
        self.acked = False
        self.rejected = False
        self.requeue = None

    async def ack(self, multiple: bool = False):
        self.acked = True

    async def reject(self, requeue: bool = False):
        self.rejected = True
        self.requeue = requeue


def make_valid_interaction_message(
    user_id="usr_0001",
    movie_id="mov_001",
    rating=5,
    comment="Excelente película",
    message_id=None,
    timestamp=None,
):
    valid_uuid = message_id or str(uuid.uuid4())
    dt = timestamp or datetime.now(timezone.utc)
    interaction = UserInteraction(
        message_id=valid_uuid,
        timestamp=dt,
        source="user-service",
        event_type="interaction.created",
        payload=UserInteractionPayload(
            user_id=user_id,
            movie_id=movie_id,
            rating=rating,
            comment=comment,
            idempotency_key=valid_uuid,
        ),
    )
    return interaction, FakeIncomingMessage(
        body=interaction.model_dump_json().encode("utf-8")
    )


# ---------------------------------------------------------------------------
# 1. Tests de Persistencia en Base de Datos (E4-P1 y E4-P2)
# ---------------------------------------------------------------------------
def test_persist_new_review_success():
    """Inserta una reseña nueva si no existía previamente."""
    interaction, _ = make_valid_interaction_message()

    inserted_docs = []

    class FakeReviewsCol:
        def find_one(self, filter_q):
            return None

        def insert_one(self, doc):
            doc["_id"] = ObjectId()
            inserted_docs.append(doc)
            mock_res = MagicMock()
            mock_res.inserted_id = doc["_id"]
            return mock_res

    class FakeDb:
        reviews = FakeReviewsCol()

    db = FakeDb()
    review_id = persist_interaction_document(db, interaction)
    assert review_id is not None
    assert len(inserted_docs) == 1
    doc = inserted_docs[0]
    assert doc["user_id"] == "usr_0001"
    assert doc["movie_id"] == "mov_001"
    assert doc["rating"] == 5
    assert doc["comment"] == "Excelente película"
    assert doc["interaction_id"] == interaction.message_id
    assert doc["submitted_at"] == interaction.timestamp


def test_persist_update_existing_review_latest_wins():
    """Actualiza una reseña existente si el nuevo mensaje es más reciente (E4-P1)."""
    old_time = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    new_time = datetime(2026, 1, 1, 12, 10, 0, tzinfo=timezone.utc)

    interaction, _ = make_valid_interaction_message(
        rating=4,
        comment="Cambié de opinión, le doy 4",
        timestamp=new_time,
    )

    existing_doc = {
        "_id": ObjectId(),
        "user_id": "usr_0001",
        "movie_id": "mov_001",
        "rating": 5,
        "comment": "Excelente",
        "submitted_at": old_time,
    }

    updated = {}

    class FakeReviewsCol:
        def find_one(self, filter_q):
            if (
                filter_q.get("user_id") == "usr_0001"
                and filter_q.get("movie_id") == "mov_001"
            ):
                return existing_doc
            return None

        def update_one(self, filter_q, update_q):
            updated["filter"] = filter_q
            updated["update"] = update_q

    class FakeDb:
        reviews = FakeReviewsCol()

    db = FakeDb()
    review_id = persist_interaction_document(db, interaction)
    assert review_id == str(existing_doc["_id"])
    assert updated["filter"] == {"_id": existing_doc["_id"]}
    set_fields = updated["update"]["$set"]
    assert set_fields["rating"] == 4
    assert set_fields["comment"] == "Cambié de opinión, le doy 4"
    assert set_fields["submitted_at"] == new_time


def test_persist_ignores_stale_out_of_order_message():
    """No sobrescribe la base si llega un mensaje viejo desordenado (E4-P2)."""
    existing_time = datetime(2026, 1, 1, 15, 0, 0, tzinfo=timezone.utc)
    stale_time = datetime(2026, 1, 1, 14, 0, 0, tzinfo=timezone.utc)

    interaction, _ = make_valid_interaction_message(
        rating=1,
        comment="Comentario viejo retrasado",
        timestamp=stale_time,
    )

    existing_doc = {
        "_id": ObjectId(),
        "user_id": "usr_0001",
        "movie_id": "mov_001",
        "rating": 5,
        "submitted_at": existing_time,
    }

    update_called = False

    class FakeReviewsCol:
        def find_one(self, filter_q):
            return existing_doc

        def update_one(self, filter_q, update_q):
            nonlocal update_called
            update_called = True

    class FakeDb:
        reviews = FakeReviewsCol()

    db = FakeDb()
    review_id = persist_interaction_document(db, interaction)
    assert review_id == str(existing_doc["_id"])
    assert update_called is False  # No modificó la base


# ---------------------------------------------------------------------------
# 2. Tests del Flujo del Consumidor de RabbitMQ (§7.4, E4-P3, E4-P8)
# ---------------------------------------------------------------------------
def test_process_message_success_persists_and_emits_event():
    """Mensaje válido se persiste, emite evento review.persisted y confirma con ack."""

    async def run():
        interaction, fake_msg = make_valid_interaction_message()

        class FakeDb:
            reviews = MagicMock()

        FakeDb.reviews.find_one.return_value = None
        insert_res = MagicMock()
        insert_res.inserted_id = ObjectId()
        FakeDb.reviews.insert_one.return_value = insert_res

        consumer = InteractionConsumer(db_getter=lambda: FakeDb())
        consumer.events_exchange = AsyncMock()
        consumer.dlx_exchange = AsyncMock()

        await consumer.process_message(fake_msg)

        assert fake_msg.acked is True
        assert fake_msg.rejected is False
        consumer.events_exchange.publish.assert_awaited_once()
        event_msg = consumer.events_exchange.publish.call_args[0][0]
        event_data = json.loads(event_msg.body.decode("utf-8"))
        assert event_data["event_type"] == "lifecycle.review.persisted"
        assert event_data["payload"]["user_id"] == "usr_0001"
        assert event_data["payload"]["rating"] == 5

    asyncio.run(run())


def test_process_message_malformed_goes_to_failed_immediately():
    """Mensaje malformado se envía directo a interactions.failed sin reintentos (E4-P3)."""

    async def run():
        malformed_msg = FakeIncomingMessage(body=b"not-json-content")

        consumer = InteractionConsumer(db_getter=lambda: MagicMock())
        consumer.dlx_exchange = AsyncMock()

        await consumer.process_message(malformed_msg)

        assert malformed_msg.acked is True
        assert malformed_msg.rejected is False
        consumer.dlx_exchange.publish.assert_awaited_once()
        call_args = consumer.dlx_exchange.publish.call_args
        assert call_args[1]["routing_key"] == "interactions.failed"
        published_msg = call_args[0][0]
        assert "Malformed" in published_msg.headers["x-failure-reason"]

    asyncio.run(run())


def test_process_message_transient_error_retries_under_limit():
    """Error transitorio con reintentos < 3 se rechaza para volver por DLX TTL (E4-P3)."""

    async def run():
        _, fake_msg = make_valid_interaction_message()
        fake_msg.headers = {
            "x-death": [{"queue": "interactions", "count": 1, "reason": "expired"}]
        }

        def failing_db():
            raise PyMongoError("Connection timed out")

        consumer = InteractionConsumer(db_getter=failing_db)
        consumer.dlx_exchange = AsyncMock()

        await consumer.process_message(fake_msg)

        # Debe ser rechazado (reject) con requeue=False para ir a interactions.retry
        assert fake_msg.rejected is True
        assert fake_msg.requeue is False
        assert fake_msg.acked is False
        consumer.dlx_exchange.publish.assert_not_called()

    asyncio.run(run())


def test_process_message_transient_error_exhausted_retries_goes_to_failed():
    """Error transitorio tras 3 reintentos se envía a interactions.failed y se confirma (E4-P3)."""

    async def run():
        _, fake_msg = make_valid_interaction_message()
        fake_msg.headers = {
            "x-death": [{"queue": "interactions", "count": 3, "reason": "expired"}]
        }

        def failing_db():
            raise PyMongoError("Cluster unavailable")

        consumer = InteractionConsumer(db_getter=failing_db)
        consumer.dlx_exchange = AsyncMock()

        await consumer.process_message(fake_msg)

        assert fake_msg.acked is True
        assert fake_msg.rejected is False
        consumer.dlx_exchange.publish.assert_awaited_once()
        call_args = consumer.dlx_exchange.publish.call_args
        assert call_args[1]["routing_key"] == "interactions.failed"
        published_msg = call_args[0][0]
        assert "Max retries exceeded" in published_msg.headers["x-failure-reason"]

    asyncio.run(run())


def test_get_retry_count_extraction():
    """Comprueba la lectura precisa del header x-death."""
    assert get_retry_count(None) == 0
    assert get_retry_count({}) == 0
    headers = {
        "x-death": [
            {"queue": "other_queue", "count": 5},
            {"queue": "interactions", "count": 2},
        ]
    }
    assert get_retry_count(headers) == 2
