import json
import uuid

from flix_common.messaging import (
    EXCHANGE_INTERACTIONS,
    EXCHANGE_LLM,
    EXCHANGE_SYSTEM_EVENTS,
    QUEUE_INTERACTIONS,
    QUEUE_INTERACTIONS_DLQ,
    QUEUE_LIFECYCLE_CATALOG,
    QUEUE_LIFECYCLE_RECOMMENDER,
    QUEUE_LLM_REQUESTS,
    QUEUE_LLM_RESPONSES,
    RK_CLEANING_DONE,
    RK_CLEANING_PROGRESS,
    RK_DATA_READY,
    RK_RECOMMENDER_READY,
    RK_REVIEW_PERSISTED,
    BaseMessage,
)


def test_messaging_constants_exchanges():
    assert EXCHANGE_SYSTEM_EVENTS == "system.events"
    assert EXCHANGE_INTERACTIONS == "interactions"
    assert EXCHANGE_LLM == "llm"


def test_messaging_constants_llm():
    assert QUEUE_LLM_REQUESTS == "llm.requests"
    assert QUEUE_LLM_RESPONSES == "llm.responses"


def test_messaging_constants_interactions():
    assert QUEUE_INTERACTIONS == "interactions"
    assert QUEUE_INTERACTIONS_DLQ == "interactions.dlq"


def test_messaging_constants_lifecycle():
    assert RK_CLEANING_PROGRESS == "lifecycle.cleaning.progress"
    assert RK_CLEANING_DONE == "lifecycle.cleaning.done"
    assert RK_DATA_READY == "lifecycle.data.ready"
    assert RK_RECOMMENDER_READY == "lifecycle.recommender.ready"
    assert RK_REVIEW_PERSISTED == "lifecycle.review.persisted"
    assert QUEUE_LIFECYCLE_CATALOG == "lifecycle.catalog"
    assert QUEUE_LIFECYCLE_RECOMMENDER == "lifecycle.recommender"


def test_base_message_creation():
    msg = BaseMessage(
        source="cleaning-agent",
        event_type="data.cleaned",
        payload={"movies_processed": 42},
    )
    # Verifica que message_id sea un UUID válido
    uuid_obj = uuid.UUID(msg.message_id)
    assert str(uuid_obj) == msg.message_id
    assert msg.source == "cleaning-agent"
    assert msg.event_type == "data.cleaned"
    assert msg.payload["movies_processed"] == 42
    assert msg.timestamp is not None


def test_base_message_json_roundtrip():
    msg = BaseMessage(
        source="catalog-service",
        event_type="movie.created",
        payload={"id": "m123", "title": "Inception"},
    )
    json_str = msg.model_dump_json()
    data = json.loads(json_str)

    restored = BaseMessage.model_validate(data)
    assert restored.message_id == msg.message_id
    assert restored.payload == msg.payload
