import json
import uuid

from flix_common.messaging import (
    EXCHANGE_SYSTEM_EVENTS,
    QUEUE_CLEANED_DATA,
    QUEUE_RAW_DATA,
    BaseMessage,
)


def test_messaging_constants():
    assert EXCHANGE_SYSTEM_EVENTS == "system.events"
    assert QUEUE_RAW_DATA == "raw-data"
    assert QUEUE_CLEANED_DATA == "cleaned-data"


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
