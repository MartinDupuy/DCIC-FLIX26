"""Constructor estandarizado de registros de auditoría (AuditEntry)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from flix_common.contracts.audit import AnomalyType, AuditEntry, EntityType


def build_audit_entry(
    entity_type: EntityType,
    entity_id: str,
    anomaly_type: AnomalyType,
    description: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    llm_justification: str | None = None,
    run_id: str | None = None,
) -> AuditEntry:
    """Crea un AuditEntry validado según el contrato central de flix_common."""
    return AuditEntry(
        entry_id=str(uuid.uuid4()),
        entity_type=entity_type,
        entity_id=str(entity_id),
        anomaly_type=anomaly_type,
        description=description,
        before=before,
        after=after,
        llm_justification=llm_justification,
        run_id=run_id,
        timestamp=datetime.now(UTC),
    )
