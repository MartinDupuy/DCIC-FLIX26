import json
import uuid

import pytest
from pydantic import ValidationError

from flix_common.contracts.interaction import (
    InteractionRequest,
    UserInteraction,
    UserInteractionPayload,
)
from flix_common.messaging import BaseMessage


def test_interaction_request_optional_idempotency():
    # Sin clave de idempotencia es válido
    req = InteractionRequest(
        user_id="usr_0001",
        movie_id="mov_123",
        rating=4,
        comment="Buena pelicula",
    )
    assert req.idempotency_key is None
    assert req.rating == 4

    # Con clave UUID válida
    valid_uuid = str(uuid.uuid4())
    req_with_key = InteractionRequest(
        user_id="usr_0001",
        movie_id="mov_123",
        rating=5,
        idempotency_key=valid_uuid,
    )
    assert req_with_key.idempotency_key == valid_uuid

    # Con clave que no es UUID debe fallar
    with pytest.raises(ValidationError):
        InteractionRequest(
            user_id="usr_0001",
            movie_id="mov_123",
            rating=5,
            idempotency_key="no-es-un-uuid",
        )


def test_interaction_request_rating_range():
    with pytest.raises(ValidationError):
        InteractionRequest(user_id="usr_0001", movie_id="mov_1", rating=0)

    with pytest.raises(ValidationError):
        InteractionRequest(user_id="usr_0001", movie_id="mov_1", rating=6)


def test_user_interaction_mandatory_idempotency_key():
    valid_uuid = str(uuid.uuid4())
    payload = UserInteractionPayload(
        user_id="usr_0001",
        movie_id="mov_123",
        rating=5,
        comment="Excelente",
        idempotency_key=valid_uuid,
    )
    msg = UserInteraction(payload=payload)
    assert msg.source == "user-service"
    assert msg.event_type == "interaction.created"
    assert msg.payload.idempotency_key == valid_uuid

    # Sin idempotency_key debe fallar
    with pytest.raises(ValidationError):
        UserInteractionPayload(
            user_id="usr_0001",
            movie_id="mov_123",
            rating=5,
        )  # type: ignore

    # Con idempotency_key invalida debe fallar
    with pytest.raises(ValidationError):
        UserInteractionPayload(
            user_id="usr_0001",
            movie_id="mov_123",
            rating=5,
            idempotency_key="invalido",
        )


def test_user_interaction_json_roundtrip():
    valid_uuid = str(uuid.uuid4())
    payload = UserInteractionPayload(
        user_id="usr_0002",
        movie_id="mov_999",
        rating=3,
        comment="Regular",
        idempotency_key=valid_uuid,
    )
    msg = UserInteraction(payload=payload)

    json_str = msg.model_dump_json()
    data = json.loads(json_str)

    # Compatible con BaseMessage
    generic = BaseMessage.model_validate(data)
    assert generic.source == "user-service"
    assert generic.payload["idempotency_key"] == valid_uuid

    # Y con UserInteraction
    restored = UserInteraction.model_validate(data)
    assert restored.payload.rating == 3
    assert restored.payload.idempotency_key == valid_uuid
