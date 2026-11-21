import uuid

import pytest
from pydantic import ValidationError

from flix_common.contracts.audit import (
    DEFAULT_CURATION_STATE,
    AnomalyType,
    AuditEntry,
    AuditMetricGroup,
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


def test_audit_entry_imputation_method_validation():
    # imputation_method solo acepta 'llm', 'fallback' o None
    entry_llm = AuditEntry(
        anomaly_type=AnomalyType.IMPUTED_RATING,
        entity_type="review",
        entity_id="rev_100",
        description="Rating imputado por modelo semántico",
        after={"rating": 8},
        llm_justification="Crítica positiva coherente con 8/10",
        imputation_method="llm",
    )
    assert entry_llm.imputation_method == "llm"

    entry_fallback = AuditEntry(
        anomaly_type=AnomalyType.IMPUTED_RATING,
        entity_type="review",
        entity_id="rev_101",
        description="Rating imputado por clasificador léxico de contingencia",
        after={"rating": 7},
        imputation_method="fallback",
    )
    assert entry_fallback.imputation_method == "fallback"

    with pytest.raises(ValidationError):
        AuditEntry(
            anomaly_type=AnomalyType.IMPUTED_RATING,
            entity_type="review",
            entity_id="rev_102",
            description="Invalido",
            imputation_method="invalid_method",  # Solo 'llm' o 'fallback'
        )


def test_audit_new_anomaly_types():
    # Verifica que los nuevos tipos de anomalía sean miembros válidos
    types_to_test = [
        (AnomalyType.TRASH_REVIEW, "review"),
        (AnomalyType.INVALID_DATE, "review"),
        (AnomalyType.INVALID_TITLE, "movie"),
        (AnomalyType.IMPUTED_RATING, "review"),
    ]
    for anom_type, entity in types_to_test:
        entry = AuditEntry(
            anomaly_type=anom_type,
            entity_type=entity,
            entity_id="id_1",
            description="Prueba",
        )
        assert entry.anomaly_type == anom_type


def test_audit_summary_response():
    breakdown = [
        AuditMetricGroup(
            anomaly_type=AnomalyType.INVALID_YEAR,
            entity_type="movie",
            count=50,
        ),
        AuditMetricGroup(
            anomaly_type=AnomalyType.IMPUTED_RATING,
            entity_type="review",
            imputation_method="llm",
            count=80,
        ),
        AuditMetricGroup(
            anomaly_type=AnomalyType.IMPUTED_RATING,
            entity_type="review",
            imputation_method="fallback",
            count=20,
        ),
    ]
    summary = AuditSummaryResponse(
        total_anomalies=150,
        by_type={"invalid_year": 50, "imputed_rating": 100},
        by_entity={"movie": 50, "review": 100},
        unresolvable_reviews_count=5,
        breakdown=breakdown,
    )
    assert summary.total_anomalies == 150
    assert summary.unresolvable_reviews_count == 5
    assert summary.by_type["invalid_year"] == 50
    assert len(summary.breakdown) == 3
    assert summary.breakdown[1].imputation_method == "llm"
    assert summary.breakdown[1].count == 80



def test_curation_state():
    state = CurationState()
    assert state.completed is False
    assert state.phase == "pending"
    assert state.started_at is None

    assert DEFAULT_CURATION_STATE.completed is False
    assert DEFAULT_CURATION_STATE.phase == "cleaning"
