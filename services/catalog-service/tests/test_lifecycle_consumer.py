from flix_common.contracts.state import SystemPhase
from flix_common.messaging import (
    RK_CLEANING_DONE,
    RK_CLEANING_PROGRESS,
    RK_DATA_READY,
    RK_RECOMMENDER_READY,
)
from lifecycle_consumer import LifecycleConsumer
from state_machine import CatalogStateMachine


def test_consumer_process_progress_event() -> None:
    sm = CatalogStateMachine(recommender_required=False)
    consumer = LifecycleConsumer(state_machine=sm, amqp_url="amqp://fake")

    event_data = {
        "event_type": RK_CLEANING_PROGRESS,
        "payload": {
            "phase": "2_deduplication",
            "progress_pct": 25.0,
            "detail": "Deduplicando catálogo",
        },
    }
    consumer.process_event(RK_CLEANING_PROGRESS, event_data)
    assert sm.get_state().progress == 25
    assert "Deduplicando" in sm.get_state().detail


def test_consumer_process_cleaning_done_event() -> None:
    sm = CatalogStateMachine(recommender_required=False)
    consumer = LifecycleConsumer(state_machine=sm, amqp_url="amqp://fake")

    event_data = {
        "event_type": RK_CLEANING_DONE,
        "payload": {
            "total_movies_cleaned": 19000,
            "total_reviews_cleaned": 50000,
            "duration_s": 12.5,
        },
    }
    consumer.process_event(RK_CLEANING_DONE, event_data)
    assert sm.get_state().curation_completed is True
    assert sm.get_state().progress == 100


def test_consumer_process_data_ready_event() -> None:
    sm = CatalogStateMachine(recommender_required=False)
    consumer = LifecycleConsumer(state_machine=sm, amqp_url="amqp://fake")

    event_data = {
        "event_type": RK_DATA_READY,
        "payload": {
            "total_movies": 19000,
            "total_reviews": 50000,
            "curation_duration_s": 15.0,
        },
    }
    consumer.process_event(RK_DATA_READY, event_data)
    state = sm.get_state()
    assert state.phase == SystemPhase.READY
    assert state.curation_completed is True


def test_consumer_process_recommender_ready_event() -> None:
    sm = CatalogStateMachine(recommender_required=True)
    consumer = LifecycleConsumer(state_machine=sm, amqp_url="amqp://fake")

    # Pasar primero a indexing
    consumer.process_event(RK_DATA_READY, {"event_type": RK_DATA_READY, "payload": {}})
    assert sm.get_state().phase == SystemPhase.INDEXING

    # recommender.ready completa la transición
    event_data = {
        "event_type": RK_RECOMMENDER_READY,
        "payload": {
            "index_size": 19000,
            "indexing_duration_s": 2.1,
        },
    }
    consumer.process_event(RK_RECOMMENDER_READY, event_data)
    assert sm.get_state().phase == SystemPhase.READY
    assert sm.get_state().recommender_ready is True


def test_consumer_unknown_or_malformed_event_ignored() -> None:
    sm = CatalogStateMachine(recommender_required=False)
    consumer = LifecycleConsumer(state_machine=sm, amqp_url="amqp://fake")

    # Evento irrelevante o desconocido
    consumer.process_event("lifecycle.unknown.event", {"event_type": "unknown"})
    assert sm.get_state().phase == SystemPhase.CLEANING
    assert sm.get_state().progress == 0
