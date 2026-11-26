import concurrent.futures

from flix_common.contracts.state import SystemPhase
from state_machine import CatalogStateMachine


def test_state_machine_initial_state() -> None:
    sm = CatalogStateMachine()
    state = sm.get_state()
    assert state.phase == SystemPhase.CLEANING
    assert state.progress == 0
    assert state.curation_completed is False
    assert state.recommender_ready is False


def test_state_machine_progress_monotonicity() -> None:
    sm = CatalogStateMachine()

    sm.on_cleaning_progress("1_normalization", 10.0, "Paso 1")
    assert sm.get_state().progress == 10

    sm.on_cleaning_progress("4_trash_reviews", 55.0, "Paso 4")
    assert sm.get_state().progress == 55

    sm.on_cleaning_progress("2_deduplication", 25.0, "Paso 2 tardío")
    assert sm.get_state().progress == 55


def test_data_ready_leaves_indexing_until_recommender_ready() -> None:
    sm = CatalogStateMachine()
    sm.on_cleaning_progress("1_normalization", 10.0)
    assert sm.get_state().phase == SystemPhase.CLEANING

    sm.on_data_ready()
    state = sm.get_state()
    assert state.phase == SystemPhase.INDEXING
    assert state.progress == 100
    assert state.curation_completed is True
    assert state.recommender_ready is False


def test_recommender_ready_after_data_ready_reaches_ready() -> None:
    sm = CatalogStateMachine()
    sm.on_data_ready()
    assert sm.get_state().phase == SystemPhase.INDEXING

    sm.on_recommender_ready()
    state = sm.get_state()
    assert state.phase == SystemPhase.READY
    assert state.recommender_ready is True

    sm.on_cleaning_progress("1_normalization", 10.0)
    assert sm.get_state().phase == SystemPhase.READY
    assert sm.get_state().progress == 100


def test_reconcile_completed_curation_stays_indexing() -> None:
    sm = CatalogStateMachine()
    sm.reconcile_from_curation(curation_completed=True)

    state = sm.get_state()
    assert state.phase == SystemPhase.INDEXING
    assert state.progress == 100
    assert state.curation_completed is True
    assert state.recommender_ready is False


def test_recommender_ready_before_curation_does_not_skip_to_ready() -> None:
    sm = CatalogStateMachine()
    sm.on_recommender_ready()

    state = sm.get_state()
    assert state.phase == SystemPhase.CLEANING
    assert state.recommender_ready is True
    assert state.curation_completed is False


def test_data_ready_after_early_recommender_ready_reaches_ready() -> None:
    sm = CatalogStateMachine()
    sm.on_recommender_ready()
    assert sm.get_state().phase == SystemPhase.CLEANING

    sm.on_data_ready()
    state = sm.get_state()
    assert state.phase == SystemPhase.READY
    assert state.progress == 100
    assert state.curation_completed is True
    assert state.recommender_ready is True


def test_state_machine_thread_safety() -> None:
    sm = CatalogStateMachine()

    def worker_progress(step: str, pct: float) -> None:
        for _ in range(50):
            sm.on_cleaning_progress(step, pct)
            _ = sm.get_state()

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [
            executor.submit(worker_progress, "1_normalization", 10.0),
            executor.submit(worker_progress, "3_orphan_reviews", 40.0),
            executor.submit(worker_progress, "6_semantic_imputation", 85.0),
            executor.submit(sm.get_state),
        ]
        concurrent.futures.wait(futures)

    assert sm.get_state().progress >= 85
