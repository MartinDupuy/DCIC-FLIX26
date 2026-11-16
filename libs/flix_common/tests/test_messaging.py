import json
import uuid

from flix_common.messaging import (
    EXCHANGE_SYSTEM_EVENTS,
    QUEUE_CATALOG_UPDATES,
    QUEUE_CLEANED_DATA,
    QUEUE_DATA_READ_REQUESTS,
    QUEUE_DATA_READ_RESPONSES,
    QUEUE_DATA_WRITE_REQUESTS,
    QUEUE_DATA_WRITE_RESPONSES,
    QUEUE_INTERACTIONS,
    QUEUE_INTERACTIONS_DLQ,
    QUEUE_LIFECYCLE_CATALOG,
    QUEUE_LIFECYCLE_RECOMMENDER,
    QUEUE_LLM_REQUESTS,
    QUEUE_LLM_RESPONSES,
    QUEUE_RAW_DATA,
    QUEUE_RECOMMENDATIONS,
    RK_CLEANING_DONE,
    RK_CLEANING_PROGRESS,
    RK_DATA_READY,
    RK_RECOMMENDER_READY,
    RK_REVIEW_PERSISTED,
    ROUTING_KEY_CATALOG_UPDATES,
    ROUTING_KEY_CLEANED_DATA,
    ROUTING_KEY_RAW_DATA,
    ROUTING_KEY_RECOMMENDATIONS,
    BaseMessage,
)


def test_messaging_constants_skeleton():
    assert EXCHANGE_SYSTEM_EVENTS == "system.events"
    assert QUEUE_RAW_DATA == "raw-data"
    assert QUEUE_CLEANED_DATA == "cleaned-data"
    assert QUEUE_RECOMMENDATIONS == "recommendations"
    assert QUEUE_CATALOG_UPDATES == "catalog-updates"
    assert ROUTING_KEY_RAW_DATA == "data.raw"
    assert ROUTING_KEY_CLEANED_DATA == "data.cleaned"
    assert ROUTING_KEY_RECOMMENDATIONS == "data.recommendations"
    assert ROUTING_KEY_CATALOG_UPDATES == "data.catalog"


def test_messaging_constants_rpc():
    assert QUEUE_DATA_READ_REQUESTS == "data.read.requests"
    assert QUEUE_DATA_READ_RESPONSES == "data.read.responses"
    assert QUEUE_DATA_WRITE_REQUESTS == "data.write.requests"
    assert QUEUE_DATA_WRITE_RESPONSES == "data.write.responses"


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
