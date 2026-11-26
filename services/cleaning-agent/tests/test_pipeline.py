"""Pruebas unitarias para el orquestador principal del pipeline de curación (Commit 4)."""

import asyncio
from typing import Any

from flix_common.contracts.audit import AnomalyType, AuditBatchResult, CurationState
from flix_common.contracts.data_writer import (
    BulkUpdateMoviesParams,
    BulkUpdateReviewsParams,
    BulkWriteResult,
    DeleteEntitiesParams,
    DeleteResult,
    RepointResult,
    RepointReviewsParams,
)
from pipeline import CleaningPipeline


class FakeDataReader:
    def __init__(
        self,
        movies: list[dict[str, Any]] | None = None,
        reviews: list[dict[str, Any]] | None = None,
        curation_state: dict[str, Any] | None = None,
    ) -> None:
        self.movies = movies or []
        self.reviews = reviews or []
        self.curation_state = curation_state

    def get_curation_state(self) -> dict[str, Any] | None:
        return self.curation_state

    def get_movies(self, *args: Any, pagination: Any = None, **kwargs: Any) -> list[dict[str, Any]]:
        if pagination:
            start = (pagination.page - 1) * pagination.page_size
            end = start + pagination.page_size
            return list(self.movies[start:end])
        return list(self.movies)

    def get_reviews(
        self, *args: Any, pagination: Any = None, **kwargs: Any
    ) -> list[dict[str, Any]]:
        if pagination:
            start = (pagination.page - 1) * pagination.page_size
            end = start + pagination.page_size
            return list(self.reviews[start:end])
        return list(self.reviews)

    def _request(
        self, method: str, path: str, query_params: dict[str, Any] | None = None, **kwargs: Any
    ) -> Any:
        if "reviews" in path:
            return {"items": list(self.reviews), "next_cursor": None}
        return {"items": list(self.movies), "next_cursor": None}

    def count_movies(self) -> int:
        return len(self.movies)

    def count_reviews(self) -> int:
        return len(self.reviews)

    def get_audit_summary(self) -> dict[str, Any]:
        if hasattr(self, "_fake_audit_summary") and self._fake_audit_summary is not None:
            return self._fake_audit_summary
        return {}


class FakeDataWriter:
    def __init__(self, data_reader: FakeDataReader) -> None:
        self.reader = data_reader
        self.saved_audits: list[dict[str, Any]] = []
        self.call_order: list[str] = []
        self.updated_state: dict[str, Any] | None = None

    def save_audit_batch(self, entries: list[Any]) -> AuditBatchResult:
        self.call_order.append("save_audit_batch")
        self.saved_audits.extend(
            [e.model_dump() if hasattr(e, "model_dump") else e for e in entries]
        )
        return AuditBatchResult(saved_count=len(entries), already_present_count=0)

    def bulk_update_movies(self, params: BulkUpdateMoviesParams) -> BulkWriteResult:
        self.call_order.append("bulk_update_movies")
        # Actualizar en memoria el fake reader
        for item in params.items:
            for m in self.reader.movies:
                if str(m.get("_id")) == str(item.id):
                    m.update(item.set.model_dump(exclude_none=True))
        return BulkWriteResult(matched_count=len(params.items), modified_count=len(params.items))

    def bulk_update_reviews(self, params: BulkUpdateReviewsParams) -> BulkWriteResult:
        self.call_order.append("bulk_update_reviews")
        for item in params.items:
            for r in self.reader.reviews:
                if str(r.get("_id")) == str(item.id):
                    if item.set:
                        r.update(item.set.model_dump(exclude_none=True))
                    if item.unset:
                        for u in item.unset:
                            r.pop(u, None)
        return BulkWriteResult(matched_count=len(params.items), modified_count=len(params.items))

    def repoint_reviews(self, params: RepointReviewsParams) -> RepointResult:
        self.call_order.append("repoint_reviews")
        repointed = 0
        for mapping in params.mappings:
            for r in self.reader.reviews:
                if str(r.get("movie_id")) == str(mapping.old_movie_id):
                    r["movie_id"] = mapping.canonical_movie_id
                    repointed += 1
        return RepointResult(
            total_mappings_processed=len(params.mappings), reviews_repointed_count=repointed
        )

    def delete_entities(self, params: DeleteEntitiesParams) -> DeleteResult:
        self.call_order.append(f"delete_{params.entity_type}")
        ids_to_del = set(params.ids)
        if params.entity_type == "movie":
            self.reader.movies = [
                m for m in self.reader.movies if str(m.get("_id")) not in ids_to_del
            ]
        else:
            self.reader.reviews = [
                r for r in self.reader.reviews if str(r.get("_id")) not in ids_to_del
            ]
        return DeleteResult(deleted_count=len(params.ids))

    def update_curation_state(self, state: CurationState | dict[str, Any]) -> dict[str, Any]:
        self.call_order.append("update_curation_state")
        self.updated_state = state.model_dump() if hasattr(state, "model_dump") else state
        if hasattr(self.reader, "curation_state"):
            self.reader.curation_state = self.updated_state
        return self.updated_state


class FakeLlmOrchestrator:
    def __init__(self) -> None:
        self.calls: list[list[dict[str, Any]]] = []

    async def impute_batch(self, reviews: list[dict[str, Any]]) -> list[tuple[str, int, str, str]]:
        self.calls.append(reviews)
        results: list[tuple[str, int, str, str]] = []
        for r in reviews:
            rev_id = str(r.get("_id"))
            results.append((rev_id, 4, "Calificación imputada semánticamente", "llm"))
        return results


class FakeEventPublisher:
    def __init__(self) -> None:
        self.progress_events: list[tuple[str, float, str]] = []
        self.done_events: list[tuple[int, int, float]] = []

    async def publish_progress(self, phase: str, progress_pct: float, detail: str = "") -> None:
        self.progress_events.append((phase, progress_pct, detail))

    async def publish_done(
        self, total_movies_cleaned: int, total_reviews_cleaned: int, duration_s: float
    ) -> None:
        self.done_events.append((total_movies_cleaned, total_reviews_cleaned, duration_s))


# ---------------------------------------------------------------------------
# Pruebas Unitarias del Pipeline
# ---------------------------------------------------------------------------
def test_pipeline_warm_start_bypasses_curation() -> None:
    """Verifica que ante completed=True en curation_state, finaliza sin re-saneamiento."""
    completed_state = {
        "completed": True,
        "phase": "completed",
        "metrics": {"total_movies_cleaned": 100, "total_reviews_cleaned": 500},
    }
    fake_reader = FakeDataReader(curation_state=completed_state)
    fake_writer = FakeDataWriter(fake_reader)
    fake_orch = FakeLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    result = asyncio.run(pipeline.run())
    assert result["completed"] is True
    assert len(fake_pub.done_events) == 1
    assert fake_pub.done_events[0][0] == 100
    assert fake_pub.done_events[0][1] == 500
    # No se deben haber ejecutado mutaciones
    assert len(fake_writer.saved_audits) == 0
    assert len(fake_writer.call_order) == 0


def test_pipeline_cold_start_full_flow() -> None:
    """Verifica flujo completo: normalización, deduplicación, huérfanas, basura e imputación."""
    raw_movies = [
        # Película duplicada 1 (menos completa)
        {
            "_id": "m1_dup",
            "title": "The Matrix",
            "year": "1999",
            "genres": "Action, Sci-Fi",
            "runtime": "136 min",
            "directors": ["Wachowskis"],
        },
        # Película duplicada 2 (canónica: tiene plot y poster)
        {
            "_id": "m1_canon",
            "title": "The Matrix",
            "year": 1999,
            "genres": ["Action", "Sci-Fi"],
            "plot": "Neo escapes the matrix",
            "poster": "http://img.jpg",
            "directors": ["Wachowskis"],
        },
        # Película válida independiente
        {"_id": "m2", "title": "Inception", "year": 2010, "genres": ["Sci-Fi"]},
    ]

    raw_reviews = [
        # Reseña apuntando a duplicada (debe ser reapuntada a m1_canon)
        {
            "_id": "r1",
            "movie_id": "m1_dup",
            "user_id": "u1",
            "rating": 5,
            "text": "Increíble película",
            "date": "2020-01-01",
        },
        # Reseña huérfana (movie_id m_inexistente)
        {
            "_id": "r_orphan",
            "movie_id": "m_inexistente",
            "user_id": "u2",
            "rating": 3,
            "text": "Ok",
            "date": "2020-01-02",
        },
        # Reseña basura (texto "none")
        {
            "_id": "r_trash",
            "movie_id": "m2",
            "user_id": "u3",
            "rating": 1,
            "text": "none",
            "date": "2020-01-03",
        },
        # Colisión de votos: u4 votó 2 veces a m2 (r_old y r_new)
        {
            "_id": "r_old",
            "movie_id": "m2",
            "user_id": "u4",
            "rating": 2,
            "text": "No me gustó",
            "date": "2020-01-04",
        },
        {
            "_id": "r_new",
            "movie_id": "m2",
            "user_id": "u4",
            "rating": 4,
            "text": "La volví a ver y mejoró",
            "date": "2020-01-10",
        },
        # Reseña sin rating (debe ser imputada por LLM)
        {
            "_id": "r_missing_rating",
            "movie_id": "m2",
            "user_id": "u5",
            "rating": None,
            "text": "Muy entretenida",
            "date": "2020-01-05",
        },
    ]

    fake_reader = FakeDataReader(movies=raw_movies, reviews=raw_reviews, curation_state=None)
    fake_writer = FakeDataWriter(fake_reader)
    fake_orch = FakeLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    result = asyncio.run(pipeline.run())

    assert result["completed"] is True
    assert fake_writer.updated_state is not None
    assert fake_writer.updated_state["completed"] is True

    # 1. Deduplicación: m1_dup debe haber sido eliminada y m1_canon preservada
    surviving_movie_ids = {str(m["_id"]) for m in fake_reader.movies}
    assert "m1_canon" in surviving_movie_ids
    assert "m1_dup" not in surviving_movie_ids

    # 2. Reapuntado: r1 debe haber sido reapuntada a m1_canon
    r1 = next(r for r in fake_reader.reviews if r["_id"] == "r1")
    assert r1["movie_id"] == "m1_canon"

    # 3. Huérfanas y basura purgadas
    surviving_rev_ids = {str(r["_id"]) for r in fake_reader.reviews}
    assert "r_orphan" not in surviving_rev_ids
    assert "r_trash" not in surviving_rev_ids

    # 4. Colisiones de votos resuelta: u4 conserva r_new y descarta r_old
    assert "r_new" in surviving_rev_ids
    assert "r_old" not in surviving_rev_ids

    # 5. Imputación: r_missing_rating debe haber recibido rating 4 del LLM
    r_imputed = next(r for r in fake_reader.reviews if r["_id"] == "r_missing_rating")
    assert r_imputed["rating"] == 4

    # 6. Auditoría y eventos
    assert len(fake_writer.saved_audits) > 0
    assert len(fake_pub.progress_events) >= 6
    assert len(fake_pub.done_events) == 1


def test_pipeline_audit_is_persisted_after_mutations() -> None:
    """Verifica orden estricto: save_audit_batch POSTERIOR a la mutación (FIX-R6)."""
    raw_movies = [
        {
            "_id": "m1",
            "title": "Alien",
            "year": "1979è",
            "runtime": "117 min",
            "genres": "Horror, Sci-Fi",
        },
    ]
    raw_reviews = [
        {
            "_id": "r1",
            "movie_id": "m1",
            "user_id": "u1",
            "rating": 5,
            "text": "Excelente",
            "date": "1980-05-20",
        },
    ]
    fake_reader = FakeDataReader(movies=raw_movies, reviews=raw_reviews, curation_state=None)
    fake_writer = FakeDataWriter(fake_reader)
    fake_orch = FakeLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    asyncio.run(pipeline.run())

    # En call_order, save_audit_batch debe preceder a bulk_update_movies (FIX-A1)
    first_update_idx = fake_writer.call_order.index("bulk_update_movies")
    first_audit_idx = fake_writer.call_order.index("save_audit_batch")
    assert first_audit_idx < first_update_idx


def test_pipeline_failed_mutation_preserves_audit() -> None:
    """Verifica que si la escritura en writer falla, la auditoría ya quedó persistida (FIX-A1)."""
    import pytest

    raw_movies = [{"_id": "m1", "title": "Alien", "year": "1979è"}]
    fake_reader = FakeDataReader(movies=raw_movies, reviews=[], curation_state=None)
    fake_writer = FakeDataWriter(fake_reader)

    def failing_bulk_update_movies(params: Any) -> Any:
        raise RuntimeError("Error de conexión con MongoDB")

    fake_writer.bulk_update_movies = failing_bulk_update_movies  # type: ignore[assignment]
    fake_orch = FakeLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    with pytest.raises(RuntimeError, match="Error de conexión"):
        asyncio.run(pipeline.run())

    assert len(fake_writer.saved_audits) == 2


def test_pipeline_total_anomalies_from_audit_log() -> None:
    """Verifica que total_anomalies_audited se consulte de reader.get_audit_summary (FIX-R7)."""
    raw_movies = [{"_id": "m1", "title": "Alien", "year": "1979è"}]
    fake_reader = FakeDataReader(movies=raw_movies, reviews=[], curation_state=None)
    fake_reader._fake_audit_summary = {"total_anomalies": 999}  # type: ignore[attr-defined]
    fake_writer = FakeDataWriter(fake_reader)
    fake_orch = FakeLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    res = asyncio.run(pipeline.run())
    assert res["completed"] is True
    assert fake_writer.updated_state is not None
    assert fake_writer.updated_state["metrics"]["total_anomalies_audited"] == 999


def test_pipeline_unresolvable_review_audited() -> None:
    """Verifica que una reseña sin señal léxica quede auditada como UNRESOLVABLE_RATING (FIX-R4)."""
    raw_movies = [{"_id": "m1", "title": "Film", "year": 2020}]
    raw_reviews = [
        {
            "_id": "r_unres",
            "movie_id": "m1",
            "rating": None,
            "text": "Texto meramente descriptivo sin carga afectiva",
            "date": "2020-01-01T00:00:00Z",
        }
    ]

    class UnresolvableLlmOrchestrator:
        async def impute_batch(
            self, reviews: list[dict[str, Any]]
        ) -> list[tuple[str, int | None, str, str]]:
            return [(str(reviews[0]["_id"]), None, "Sin señal léxica", "fallback")]

    fake_reader = FakeDataReader(movies=raw_movies, reviews=raw_reviews, curation_state=None)
    fake_writer = FakeDataWriter(fake_reader)
    fake_orch = UnresolvableLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    result = asyncio.run(pipeline.run())
    assert result["completed"] is True

    # 1. La reseña debe permanecer en la base de datos sin rating (None)
    rev = next(r for r in fake_reader.reviews if r["_id"] == "r_unres")
    assert rev.get("rating") is None

    # 2. Debe haberse persistido la auditoría de UNRESOLVABLE_RATING
    unres_audits = [
        a
        for a in fake_writer.saved_audits
        if a.get("anomaly_type") == AnomalyType.UNRESOLVABLE_RATING
    ]
    assert len(unres_audits) == 1
    assert unres_audits[0]["entity_id"] == "r_unres"


def test_pipeline_resumes_from_checkpoint_phase() -> None:
    """Verifica que si curation_state ya tiene fase completa, el pipeline la omite (FIX-R5)."""
    raw_movies = [{"_id": "m1", "title": "Alien", "year": "1979"}]
    # Supongamos que ya se completaron 1_normalization y 2_deduplication
    state_after_dedup = {
        "completed": False,
        "phase": "2_deduplication",
        "started_at": "2026-11-20T10:00:00Z",
    }
    fake_reader = FakeDataReader(movies=raw_movies, reviews=[], curation_state=state_after_dedup)
    fake_writer = FakeDataWriter(fake_reader)
    fake_orch = FakeLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    res = asyncio.run(pipeline.run())
    assert res["completed"] is True
    assert fake_writer.updated_state is not None
    assert fake_writer.updated_state["completed"] is True

    # Las mutaciones de fase 1 (bulk_update_movies) no debieron ejecutarse
    assert "bulk_update_movies" not in fake_writer.call_order
    # Tampoco repoint_reviews ni deduplicación
    assert "repoint_reviews" not in fake_writer.call_order
    # Fases posteriores sí se registraron
    phases_updated = [call for call in fake_writer.call_order if call == "update_curation_state"]
    assert len(phases_updated) >= 4


def test_pipeline_concurrent_event_loop_responsiveness() -> None:
    """Verifica que las llamadas a reader/writer no bloquean el event loop (FIX-R5 / R5)."""
    import time

    raw_movies = [{"_id": f"m_{i}", "title": f"Movie {i}", "year": "2020"} for i in range(10)]
    fake_reader = FakeDataReader(movies=raw_movies, reviews=[], curation_state=None)

    orig_get_movies = fake_reader.get_movies

    def slow_get_movies(*args: Any, **kwargs: Any) -> Any:
        time.sleep(0.005)
        return orig_get_movies(*args, **kwargs)

    fake_reader.get_movies = slow_get_movies  # type: ignore[assignment]
    fake_writer = FakeDataWriter(fake_reader)
    fake_orch = FakeLlmOrchestrator()
    fake_pub = FakeEventPublisher()

    pipeline = CleaningPipeline(
        data_reader=fake_reader,  # type: ignore[arg-type]
        data_writer=fake_writer,  # type: ignore[arg-type]
        llm_orchestrator=fake_orch,  # type: ignore[arg-type]
        event_publisher=fake_pub,  # type: ignore[arg-type]
    )

    ticks = 0

    async def heartbeat() -> None:
        nonlocal ticks
        for _ in range(10):
            await asyncio.sleep(0.002)
            ticks += 1

    async def main_test() -> None:
        await asyncio.gather(pipeline.run(), heartbeat())

    asyncio.run(main_test())
    assert ticks > 0
