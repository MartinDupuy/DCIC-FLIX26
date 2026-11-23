import asyncio
from unittest.mock import MagicMock

import pytest
from consumer import RecommenderLifecycleConsumer
from domain import Movie, Review
from flix_common.messaging import RK_CLEANING_DONE, RK_DATA_READY
from state import RecommenderState, RecommenderStatus


class DummyLoader:
    def __init__(self, delay: float = 0.01) -> None:
        self.delay = delay
        self.calls = 0

    def load_all(self) -> tuple[list[Movie], list[Review]]:
        self.calls += 1
        import time
        time.sleep(self.delay)
        return (
            [Movie(id="m1", title="Test Movie")],
            [Review(id="r1", movie_id="m1", user_id="u1", rating=5.0)],
        )


@pytest.mark.anyio
async def test_recommender_state_initial_and_trigger() -> None:
    dummy_loader = DummyLoader()
    state = RecommenderState(loader=dummy_loader)

    assert state.status == RecommenderStatus.WAITING
    assert state.movies_count == 0
    assert state.reviews_count == 0

    success = await state.trigger_indexing(trigger_source="unit_test")
    assert success is True
    assert state.status == RecommenderStatus.BUILDING
    assert state.movies_count == 1
    assert state.reviews_count == 1
    assert dummy_loader.calls == 1


@pytest.mark.anyio
async def test_concurrency_protection_lock() -> None:
    dummy_loader = DummyLoader(delay=0.05)
    state = RecommenderState(loader=dummy_loader)

    # Disparar dos indexados concurrentemente
    results = await asyncio.gather(
        state.trigger_indexing(trigger_source="task_1"),
        state.trigger_indexing(trigger_source="task_2"),
    )

    # Solo uno debe haberse ejecutado (el otro descartado por lock)
    assert True in results
    assert False in results
    assert dummy_loader.calls == 1


@pytest.mark.anyio
async def test_consumer_event_dispatch() -> None:
    mock_state = MagicMock()
    mock_state.trigger_indexing = MagicMock(return_value=asyncio.sleep(0))
    consumer = RecommenderLifecycleConsumer(state=mock_state, amqp_url="amqp://dummy")

    event_data = {
        "event_type": RK_DATA_READY,
        "payload": {
            "total_movies": 19000,
            "total_reviews": 50000,
            "data_version": "v1.0",
        },
    }

    await consumer.process_event(RK_DATA_READY, event_data)
    # Ceder control al loop para que la tarea creada se ejecute
    await asyncio.sleep(0.01)
    mock_state.trigger_indexing.assert_called_once_with(
        trigger_source=f"event:{RK_DATA_READY}",
        data_version="v1.0",
    )


@pytest.mark.anyio
async def test_consumer_cleaning_done_dispatch() -> None:
    mock_state = MagicMock()
    mock_state.trigger_indexing = MagicMock(return_value=asyncio.sleep(0))
    consumer = RecommenderLifecycleConsumer(state=mock_state, amqp_url="amqp://dummy")

    event_data = {
        "event_type": RK_CLEANING_DONE,
        "payload": {
            "total_movies_cleaned": 19000,
            "total_reviews_cleaned": 50000,
            "duration_s": 10.0,
        },
    }

    await consumer.process_event(RK_CLEANING_DONE, event_data)
    await asyncio.sleep(0.01)
    mock_state.trigger_indexing.assert_called_once_with(
        trigger_source=f"event:{RK_CLEANING_DONE}",
        data_version=None,
    )
