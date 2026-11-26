import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from consumer import RecommenderLifecycleConsumer
from domain import Movie, Review
from flix_common.messaging import RK_CLEANING_DONE, RK_DATA_READY
from state import RecommenderState, RecommenderStatus
from svd_model import SVDCollaborativeModel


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
    assert state.status == RecommenderStatus.READY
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


@pytest.mark.anyio
async def test_recommender_ready_event_published() -> None:
    dummy_loader = DummyLoader()
    mock_publisher = AsyncMock()
    state = RecommenderState(loader=dummy_loader, publisher=mock_publisher)

    success = await state.trigger_indexing(
        trigger_source="event:data.ready",
        data_version="v2.5",
    )
    assert success is True
    assert state.status == RecommenderStatus.READY
    mock_publisher.publish_ready.assert_awaited_once()

    call_kwargs = mock_publisher.publish_ready.call_args.kwargs
    assert call_kwargs["total_movies"] == 1
    assert call_kwargs["total_users"] == 1
    assert call_kwargs["data_version"] == "v2.5"
    assert call_kwargs["indexing_duration_s"] >= 0.0


@pytest.mark.anyio
async def test_idempotency_does_not_rebuild_same_data_version() -> None:
    dummy_loader = DummyLoader()
    mock_publisher = AsyncMock()
    state = RecommenderState(loader=dummy_loader, publisher=mock_publisher)

    # 1. Primera construcción
    await state.trigger_indexing(trigger_source="event:data.ready", data_version="v1.0")
    assert dummy_loader.calls == 1
    assert mock_publisher.publish_ready.await_count == 1

    # 2. Llegada de un nuevo evento con la MISMA versión de datos
    await state.trigger_indexing(trigger_source="event:data.clean", data_version="v1.0")
    # NO debe reconstruir (calls sigue siendo 1)
    assert dummy_loader.calls == 1
    # Pero SÍ vuelve a emitir el evento recommender.ready
    assert mock_publisher.publish_ready.await_count == 2


@pytest.mark.anyio
async def test_rebuild_when_data_version_changes() -> None:
    dummy_loader = DummyLoader()
    mock_publisher = AsyncMock()
    state = RecommenderState(loader=dummy_loader, publisher=mock_publisher)

    # 1. Versión v1.0
    await state.trigger_indexing(trigger_source="event:data.ready", data_version="v1.0")
    assert dummy_loader.calls == 1

    # 2. Versión v2.0 (cambió la versión): sí reconstruye
    await state.trigger_indexing(trigger_source="event:data.clean", data_version="v2.0")
    assert dummy_loader.calls == 2
    assert state.data_version == "v2.0"


@pytest.mark.anyio
async def test_state_failed_after_exhausting_retries() -> None:
    class FailingLoader:
        def __init__(self) -> None:
            self.calls = 0

        def load_all(self) -> tuple[list[Movie], list[Review]]:
            self.calls += 1
            raise RuntimeError("Fallo irrecuperable en data-reader")

    failing_loader = FailingLoader()
    state = RecommenderState(loader=failing_loader, max_retries=2)

    success = await state.trigger_indexing(trigger_source="unit_test")
    assert success is False
    assert state.status == RecommenderStatus.FAILED
    assert failing_loader.calls == 2


@pytest.mark.anyio
async def test_injected_w_svd_reaches_user_recommender_index() -> None:
    dummy_loader = DummyLoader()
    state = RecommenderState(loader=dummy_loader, w_svd=0.35)

    success = await state.trigger_indexing(trigger_source="unit_test")
    assert success is True
    assert state.user_recommender_index is not None
    assert state.user_recommender_index.w_svd == pytest.approx(0.35)


@pytest.mark.anyio
async def test_svd_skipped_when_w_svd_is_zero() -> None:
    dummy_loader = DummyLoader()
    state = RecommenderState(loader=dummy_loader, w_svd=0.0)

    with patch.object(SVDCollaborativeModel, "fit") as mock_fit:
        success = await state.trigger_indexing(trigger_source="unit_test")

    assert success is True
    mock_fit.assert_not_called()
    assert state.svd_model is None


@pytest.mark.anyio
async def test_svd_fitted_when_w_svd_is_positive() -> None:
    dummy_loader = DummyLoader()
    state = RecommenderState(loader=dummy_loader, w_svd=0.5)

    with patch.object(SVDCollaborativeModel, "fit") as mock_fit:
        success = await state.trigger_indexing(trigger_source="unit_test")

    assert success is True
    mock_fit.assert_called_once()
    assert state.svd_model is not None


@pytest.mark.xfail(
    strict=True,
    reason="consumer dispara doble indexación ante cleaning.done y data.ready",
)
@pytest.mark.anyio
async def test_no_double_indexing_on_cleaning_done_and_data_ready() -> None:
    dummy_loader = DummyLoader()
    state = RecommenderState(loader=dummy_loader)
    consumer = RecommenderLifecycleConsumer(state=state, amqp_url="amqp://dummy")

    await consumer.process_event(
        RK_CLEANING_DONE,
        {
            "event_type": RK_CLEANING_DONE,
            "payload": {"total_movies_cleaned": 1, "total_reviews_cleaned": 1, "duration_s": 0.1},
        },
    )
    await consumer.process_event(
        RK_DATA_READY,
        {
            "event_type": RK_DATA_READY,
            "payload": {"total_movies": 1, "total_reviews": 1},
        },
    )

    assert dummy_loader.calls == 1

