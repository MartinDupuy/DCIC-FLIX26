import json
import uuid

import pytest
from pydantic import ValidationError

from flix_common.contracts.audit import AuditEntry, CurationState


def test_audit_entry_creation():
    entry = AuditEntry(
        anomaly_type="corrupt_year",
        entity_type="movie",
        entity_id="mov_123",
        description="Año convertido de '1994' a 1994",
        before={"year": "1994"},
        after={"year": 1994},
    )
    uuid_obj = uuid.UUID(entry.entry_id)
    assert str(uuid_obj) == entry.entry_id
    assert entry.anomaly_type == "corrupt_year"
    assert entry.entity_type == "movie"
    assert entry.before == {"year": "1994"}
    assert entry.after == {"year": 1994}
    assert entry.timestamp is not None


def test_audit_entry_entity_type_validation():
    # Solo permite "movie" o "review"
    AuditEntry(
        anomaly_type="orphan_review",
        entity_type="review",
        entity_id="rev_1",
        description="Reseña huérfana eliminada",
    )

    with pytest.raises(ValidationError):
        AuditEntry(
            anomaly_type="invalid",
            entity_type="user",  # Solo movie o review
            entity_id="u_1",
            description="Invalido",
        )


def test_curation_state():
    state = CurationState()
    assert state.completed is False
    assert state.phase == "pending"
    assert state.started_at is None
    assert state.completed_at is None
    assert state.metrics == {}

    # Estado activo con métricas
    active = CurationState(
        completed=True,
        phase="done",
        metrics={"movies_deduplicated": 5, "ratings_imputed": 12},
    )
    assert active.completed is True
    assert active.metrics["ratings_imputed"] == 12


def test_audit_entry_json_roundtrip():
    entry = AuditEntry(
        anomaly_type="imputed_rating",
        entity_type="review",
        entity_id="rev_55",
        description="Rating inferido por LLM",
        before={"rating": None},
        after={"rating": 4},
        llm_justification="El texto expresa entusiasmo razonable",
    )
    json_str = entry.model_dump_json()
    data = json.loads(json_str)

    restored = AuditEntry.model_validate(data)
    assert restored.entry_id == entry.entry_id
    assert restored.llm_justification == "El texto expresa entusiasmo razonable"
    assert restored.entity_type == "review"
