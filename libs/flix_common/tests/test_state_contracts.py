from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from flix_common.contracts.state import (
    PROGRESS_MILESTONES,
    SystemPhase,
    SystemState,
)


def test_system_phase_enum_values():
    assert SystemPhase.CLEANING == "cleaning"
    assert SystemPhase.INDEXING == "indexing"
    assert SystemPhase.READY == "ready"
    assert len(SystemPhase) == 3


def test_progress_milestones_mapping():
    assert len(PROGRESS_MILESTONES) == 7
    assert PROGRESS_MILESTONES["1_normalization"] == 10
    assert PROGRESS_MILESTONES["2_deduplication"] == 25
    assert PROGRESS_MILESTONES["3_orphan_reviews"] == 40
    assert PROGRESS_MILESTONES["4_trash_reviews"] == 55
    assert PROGRESS_MILESTONES["5_vote_collisions"] == 70
    assert PROGRESS_MILESTONES["6_semantic_imputation"] == 85
    assert PROGRESS_MILESTONES["7_completed"] == 100


def test_system_state_defaults():
    state = SystemState()
    assert state.phase == SystemPhase.CLEANING
    assert state.progress == 0
    assert state.curation_completed is False
    assert state.recommender_ready is False
    assert state.detail == ""
    assert isinstance(state.updated_at, datetime)


def test_system_state_explicit():
    now = datetime.now(timezone.utc)
    state = SystemState(
        phase=SystemPhase.READY,
        progress=100,
        curation_completed=True,
        recommender_ready=True,
        detail="Sistema listo para operar",
        updated_at=now,
    )
    assert state.phase == SystemPhase.READY
    assert state.progress == 100
    assert state.curation_completed is True
    assert state.recommender_ready is True
    assert state.detail == "Sistema listo para operar"
    assert state.updated_at == now


def test_system_state_validation():
    # Progress out of bounds (< 0 or > 100)
    with pytest.raises(ValidationError):
        SystemState(progress=-1)

    with pytest.raises(ValidationError):
        SystemState(progress=101)

    # Invalid phase
    with pytest.raises(ValidationError):
        SystemState(phase="degraded")  # Only 'cleaning', 'indexing', 'ready'
