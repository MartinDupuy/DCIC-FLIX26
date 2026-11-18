import json

import pytest
from pydantic import ValidationError

from flix_common.contracts.lifecycle import (
    CleaningDoneEvent,
    CleaningDonePayload,
    CleaningProgressEvent,
    CleaningProgressPayload,
    DataReadyEvent,
    DataReadyPayload,
    RecommenderReadyEvent,
    RecommenderReadyPayload,
    ReviewPersistedEvent,
    ReviewPersistedPayload,
)
from flix_common.messaging import (
    RK_CLEANING_DONE,
    RK_CLEANING_PROGRESS,
    RK_DATA_READY,
    RK_RECOMMENDER_READY,
    RK_REVIEW_PERSISTED,
    BaseMessage,
)


def test_cleaning_progress_event_validation():
    payload = CleaningProgressPayload(
        phase="deduplication",
        progress_pct=15.5,
        detail="Procesando películas duplicadas",
    )
    event = CleaningProgressEvent(payload=payload)
    assert event.source == "cleaning-agent"
    assert event.event_type == RK_CLEANING_PROGRESS
    assert event.payload.phase == "deduplication"
    assert event.payload.progress_pct == 15.5

    # Validar límites de progreso (0 a 100)
    with pytest.raises(ValidationError):
        CleaningProgressPayload(phase="test", progress_pct=-1.0)

    with pytest.raises(ValidationError):
        CleaningProgressPayload(phase="test", progress_pct=100.1)


def test_cleaning_progress_event_json_roundtrip():
    payload = CleaningProgressPayload(
        phase="years", progress_pct=45.0, detail="Normalizando años"
    )
    event = CleaningProgressEvent(payload=payload)

    json_str = event.model_dump_json()
    data = json.loads(json_str)

    # Puede ser consumido por un consumidor genérico como BaseMessage
    generic = BaseMessage.model_validate(data)
    assert generic.event_type == RK_CLEANING_PROGRESS
    assert generic.payload["phase"] == "years"

    # Y también por un consumidor tipado específico
    typed = CleaningProgressEvent.model_validate(data)
    assert typed.payload.progress_pct == 45.0


def test_cleaning_done_event():
    payload = CleaningDonePayload(
        total_movies_cleaned=100,
        total_reviews_cleaned=500,
        duration_s=12.4,
    )
    event = CleaningDoneEvent(payload=payload)
    assert event.source == "cleaning-agent"
    assert event.event_type == RK_CLEANING_DONE
    assert event.payload.total_movies_cleaned == 100


def test_data_ready_event():
    payload = DataReadyPayload(
        total_movies=20000,
        total_reviews=80000,
        curation_duration_s=45.2,
    )
    event = DataReadyEvent(payload=payload)
    assert event.source == "cleaning-agent"
    assert event.event_type == RK_DATA_READY
    assert event.payload.total_movies == 20000


def test_recommender_ready_event():
    payload = RecommenderReadyPayload(index_size=15000, indexing_duration_s=3.5)
    event = RecommenderReadyEvent(payload=payload)
    assert event.source == "recommender-service"
    assert event.event_type == RK_RECOMMENDER_READY
    assert event.payload.index_size == 15000


def test_review_persisted_event():
    payload = ReviewPersistedPayload(
        review_id="rev_123",
        movie_id="mov_456",
        user_id="usr_0001",
        rating=5,
    )
    event = ReviewPersistedEvent(payload=payload)
    assert event.source == "data-writer"
    assert event.event_type == RK_REVIEW_PERSISTED
    assert event.payload.rating == 5

    # Rating fuera de rango
    with pytest.raises(ValidationError):
        ReviewPersistedPayload(
            review_id="r",
            movie_id="m",
            user_id="u",
            rating=6,
        )
