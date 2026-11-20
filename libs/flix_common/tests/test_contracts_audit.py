import uuid

import pytest
from pydantic import ValidationError

from flix_common.contracts.audit import (
    DEFAULT_CURATION_STATE,
    AnomalyType,
    AuditEntry,
    AuditSummaryResponse,
    CurationState,
)


def test_audit_entry_creation():
    entry = AuditEntry(
        anomaly_type=AnomalyType.INVALID_YEAR,
        entity_type="movie",
        entity_id="mov_123",
        description="Año convertido de '1994' a 1994",
        before={"year": "1994"},
        after={"year": 1994},
        run_id="run_01",
    )
    uuid_obj = uuid.UUID(entry.entry_id)
    assert str(uuid_obj) == entry.entry_id
    assert entry.anomaly_type == AnomalyType.INVALID_YEAR
    assert entry.entity_type == "movie"
    assert entry.entity_id == "mov_123"
    assert entry.before == {"year": "1994"}
    assert entry.after == {"year": 1994}
    assert entry.run_id == "run_01"
    assert entry.timestamp is not None


def test_audit_entry_defaults():
    # run_id es opcional (None por defecto)
    entry = AuditEntry(
        anomaly_type=AnomalyType.ORPHAN_REVIEW,
        entity_type="review",
        entity_id="rev_1",
        description="Reseña huérfana eliminada",
    )
    assert entry.run_id is None
    assert entry.llm_justification is None


def test_audit_entry_entity_type_validation():
    # Solo permite "movie" o "review"
    AuditEntry(
        anomaly_type=AnomalyType.ORPHAN_REVIEW,
        entity_type="review",
        entity_id="rev_1",
        description="Reseña huérfana eliminada",
    )

    with pytest.raises(ValidationError):
        AuditEntry(
            anomaly_type=AnomalyType.INVALID_RATING,
            entity_type="user",  # Solo movie o review
            entity_id="u_1",
            description="Invalido",
        )


def test_audit_entry_anomaly_type_validation():
    # Debe ser miembro del enum AnomalyType
    with pytest.raises(ValidationError):
        AuditEntry(
            anomaly_type="unregistered_anomaly",
            entity_type="movie",
            entity_id="mov_1",
            description="Invalido",
        )


def test_audit_summary_response():
    summary = AuditSummaryResponse(
        total_anomalies=150,
        by_type={"invalid_year": 50, "orphan_review": 100},
        by_entity={"movie": 50, "review": 100},
        unresolvable_reviews_count=5,
    )
    assert summary.total_anomalies == 150
    assert summary.unresolvable_reviews_count == 5
    assert summary.by_type["invalid_year"] == 50


def test_curation_state():
    state = CurationState()
    assert state.completed is False
    assert state.phase == "pending"
    assert state.started_at is None

    assert DEFAULT_CURATION_STATE.completed is False
    assert DEFAULT_CURATION_STATE.phase == "cleaning"
