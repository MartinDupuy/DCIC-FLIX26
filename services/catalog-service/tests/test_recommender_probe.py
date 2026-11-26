import asyncio
import json
from io import BytesIO
from urllib.error import URLError

from flix_common.contracts.state import SystemPhase
from recommender_probe import fetch_recommender_ready, watch_recommender
from state_machine import CatalogStateMachine


class _FakeResponse:
    def __init__(self, status: int, body: dict) -> None:
        self.status = status
        self._buf = BytesIO(json.dumps(body).encode("utf-8"))

    def read(self) -> bytes:
        return self._buf.read()

    def __enter__(self):
        return self

    def __exit__(self, *args) -> None:
        pass


def test_fetch_recommender_ready_returns_true_when_ready(monkeypatch) -> None:
    monkeypatch.setattr(
        "recommender_probe.urlopen",
        lambda req, timeout=2.0: _FakeResponse(200, {"details": {"status": "ready"}}),
    )
    assert fetch_recommender_ready("http://recommender-service:8000") is True


def test_fetch_recommender_ready_returns_false_when_building(monkeypatch) -> None:
    monkeypatch.setattr(
        "recommender_probe.urlopen",
        lambda req, timeout=2.0: _FakeResponse(200, {"details": {"status": "building"}}),
    )
    assert fetch_recommender_ready("http://recommender-service:8000") is False


def test_fetch_recommender_ready_returns_false_on_network_error(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise URLError("Connection refused")

    monkeypatch.setattr("recommender_probe.urlopen", fail)
    assert fetch_recommender_ready("http://recommender-service:8000") is False


def test_watch_recommender_ready_on_startup_reaches_ready() -> None:
    sm = CatalogStateMachine()
    sm.reconcile_from_curation(curation_completed=True)
    assert sm.get_state().phase == SystemPhase.INDEXING

    asyncio.run(watch_recommender(sm, fetch=lambda: True, interval_s=0.01))

    state = sm.get_state()
    assert state.phase == SystemPhase.READY
    assert state.recommender_ready is True


def test_watch_recommender_ready_on_third_attempt() -> None:
    sm = CatalogStateMachine()
    sm.on_data_ready()
    attempts = 0

    def fake_fetch() -> bool:
        nonlocal attempts
        attempts += 1
        return attempts >= 3

    asyncio.run(watch_recommender(sm, fetch=fake_fetch, interval_s=0.01))

    assert attempts == 3
    state = sm.get_state()
    assert state.phase == SystemPhase.READY
    assert state.recommender_ready is True


def test_watch_recommender_unreachable_stays_indexing_and_cancels_cleanly() -> None:
    sm = CatalogStateMachine()
    sm.on_data_ready()

    async def runner() -> None:
        task = asyncio.create_task(
            watch_recommender(sm, fetch=lambda: False, interval_s=0.01)
        )
        await asyncio.sleep(0.05)
        assert sm.get_state().phase == SystemPhase.INDEXING
        assert not task.done()
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(runner())
    assert sm.get_state().phase == SystemPhase.INDEXING
    assert sm.get_state().recommender_ready is False


def test_watch_recommender_exits_when_ready_via_event() -> None:
    sm = CatalogStateMachine()
    sm.on_data_ready()

    async def runner() -> None:
        task = asyncio.create_task(
            watch_recommender(sm, fetch=lambda: False, interval_s=0.01)
        )
        await asyncio.sleep(0.02)
        sm.on_recommender_ready()
        await asyncio.wait_for(task, timeout=1.0)
        assert task.done()

    asyncio.run(runner())
    assert sm.get_state().phase == SystemPhase.READY
