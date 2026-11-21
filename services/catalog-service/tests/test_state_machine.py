import concurrent.futures

from flix_common.contracts.state import SystemPhase
from state_machine import CatalogStateMachine


def test_state_machine_initial_state() -> None:
    sm = CatalogStateMachine(recommender_required=False)
    state = sm.get_state()
    assert state.phase == SystemPhase.CLEANING
    assert state.progress == 0
    assert state.curation_completed is False
    assert state.recommender_ready is False


def test_state_machine_progress_monotonicity() -> None:
    sm = CatalogStateMachine(recommender_required=False)

    sm.on_cleaning_progress("1_normalization", 10.0, "Paso 1")
    assert sm.get_state().progress == 10

    sm.on_cleaning_progress("4_trash_reviews", 55.0, "Paso 4")
    assert sm.get_state().progress == 55

    # Evento fuera de orden o tardío: el progreso no debe retroceder
    sm.on_cleaning_progress("2_deduplication", 25.0, "Paso 2 tardío")
    assert sm.get_state().progress == 55


def test_state_machine_phase_transitions_recommender_false() -> None:
    sm = CatalogStateMachine(recommender_required=False)

    sm.on_cleaning_progress("3_orphan_reviews", 40.0)
    assert sm.get_state().phase == SystemPhase.CLEANING

    # data.ready pasa directo a READY si recommender_required es False
    sm.on_data_ready()
    state = sm.get_state()
    assert state.phase == SystemPhase.READY
    assert state.progress == 100
    assert state.curation_completed is True
    assert state.recommender_ready is True

    # Evento de progreso tardío no hace retroceder la fase
    sm.on_cleaning_progress("1_normalization", 10.0)
    assert sm.get_state().phase == SystemPhase.READY
    assert sm.get_state().progress == 100


def test_state_machine_phase_transitions_recommender_true() -> None:
    sm = CatalogStateMachine(recommender_required=True)

    sm.on_cleaning_progress("1_normalization", 10.0)
    assert sm.get_state().phase == SystemPhase.CLEANING

    # Con recomendador requerido, data.ready pasa a INDEXING
    sm.on_data_ready()
    state_idx = sm.get_state()
    assert state_idx.phase == SystemPhase.INDEXING
    assert state_idx.curation_completed is True
    assert state_idx.recommender_ready is False

    # recommender.ready completa la transición a READY
    sm.on_recommender_ready()
    state_ready = sm.get_state()
    assert state_ready.phase == SystemPhase.READY
    assert state_ready.recommender_ready is True


def test_state_machine_reconcile_warm_start() -> None:
    # Simula segundo arranque (§4.B) con curación ya realizada
    sm = CatalogStateMachine(recommender_required=False)
    sm.reconcile_from_curation(curation_completed=True)

    state = sm.get_state()
    assert state.phase == SystemPhase.READY
    assert state.progress == 100
    assert state.curation_completed is True
    assert state.recommender_ready is True


def test_state_machine_thread_safety() -> None:
    sm = CatalogStateMachine(recommender_required=False)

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
