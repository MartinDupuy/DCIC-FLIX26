import os
import threading
from datetime import UTC, datetime

from flix_common.contracts.state import (
    PROGRESS_MILESTONES,
    SystemPhase,
    SystemState,
)

# Jerarquía ordinal de fases para asegurar monotonía estricta
PHASE_ORDER = {
    SystemPhase.CLEANING: 0,
    SystemPhase.INDEXING: 1,
    SystemPhase.READY: 2,
}


class CatalogStateMachine:
    """Máquina de estados en memoria para el catálogo con monotonía y seguridad de hilos."""

    def __init__(self, recommender_required: bool | None = None) -> None:
        self._lock = threading.Lock()
        if recommender_required is not None:
            self.recommender_required = recommender_required
        else:
            env_val = os.getenv("RECOMMENDER_REQUIRED", "false").lower()
            self.recommender_required = env_val in ("1", "true", "yes")

        self._state = SystemState(
            phase=SystemPhase.CLEANING,
            progress=0,
            curation_completed=False,
            recommender_ready=False,
            detail="Esperando inicio o progreso de curación",
            updated_at=datetime.now(UTC),
        )

    def get_state(self) -> SystemState:
        """Devuelve una copia inmutable del estado actual protegida por el cerrojo."""
        with self._lock:
            return self._state.model_copy()

    def reset_for_demo(self) -> None:
        """Reinicia la máquina de estados a cleaning 0% con fines de demostración en vivo."""
        with self._lock:
            self._state.phase = SystemPhase.CLEANING
            self._state.progress = 0
            self._state.curation_completed = False
            self._state.recommender_ready = False
            self._state.detail = "Iniciando saneamiento de datos..."
            self._state.updated_at = datetime.now(UTC)

    def reconcile_from_curation(
        self, curation_completed: bool, phase_hint: str = "completed"
    ) -> None:
        """Reconcilia el estado en el arranque (§4.B) a partir de data-reader."""
        with self._lock:
            if not curation_completed:
                return

            self._state.curation_completed = True
            self._state.progress = 100

            if not self.recommender_required:
                self._state.phase = SystemPhase.READY
                self._state.recommender_ready = True
                self._state.detail = "Datos de curación listos. Sistema operativo"
            else:
                if PHASE_ORDER[self._state.phase] < PHASE_ORDER[SystemPhase.INDEXING]:
                    self._state.phase = SystemPhase.INDEXING
                    self._state.detail = (
                        "Curación completada. Esperando inicialización del recomendador"
                    )

            self._state.updated_at = datetime.now(UTC)

    def on_cleaning_progress(
        self, step: str, percentage: float, message: str = ""
    ) -> None:
        """Registra un evento de progreso de curación."""
        with self._lock:
            # Si ya avanzó más allá de cleaning, ignorar retrocesos
            if PHASE_ORDER[self._state.phase] > PHASE_ORDER[SystemPhase.CLEANING]:
                return

            # Mapear paso canónico o usar el porcentaje recibido
            milestone_pct = PROGRESS_MILESTONES.get(step)
            eff_pct = milestone_pct if milestone_pct is not None else int(percentage)
            new_progress = max(self._state.progress, min(100, eff_pct))

            self._state.progress = new_progress
            self._state.detail = (
                message or f"Curación en progreso: {step} ({new_progress}%)"
            )
            self._state.updated_at = datetime.now(UTC)

    def on_cleaning_done(self, duration_s: float | None = None) -> None:
        """Registra la finalización de la curación de datos."""
        with self._lock:
            self._state.curation_completed = True
            self._state.progress = 100
            self._state.detail = "Curación de datos finalizada"
            self._state.updated_at = datetime.now(UTC)

    def on_data_ready(self, dataset_version: str | None = None) -> None:
        """Registra la señal de datos listos en base de datos."""
        with self._lock:
            self._state.curation_completed = True
            self._state.progress = 100

            if not self.recommender_required:
                self._state.phase = SystemPhase.READY
                self._state.recommender_ready = True
                self._state.detail = (
                    "Datos e índices preparados. Plataforma en estado operativo"
                )
            else:
                if PHASE_ORDER[self._state.phase] < PHASE_ORDER[SystemPhase.INDEXING]:
                    self._state.phase = SystemPhase.INDEXING
                    self._state.detail = (
                        "Datos listos. Indexando modelo de recomendaciones"
                    )

            self._state.updated_at = datetime.now(UTC)

    def on_recommender_ready(self) -> None:
        """Registra la señal de que el recomendador está operativo."""
        with self._lock:
            self._state.recommender_ready = True
            self._state.phase = SystemPhase.READY
            self._state.progress = 100
            self._state.detail = "Recomendador e índices listos. Sistema operativo"
            self._state.updated_at = datetime.now(UTC)
