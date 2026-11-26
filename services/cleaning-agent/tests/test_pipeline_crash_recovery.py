import asyncio
import copy
from typing import Any

import pytest
from flix_common.contracts.audit import AuditBatchResult
from pipeline import CleaningPipeline
from test_pipeline import FakeDataReader, FakeDataWriter, FakeEventPublisher


class IdempotentFaultyWriter(FakeDataWriter):
    def __init__(
        self,
        data_reader: FakeDataReader,
        fail_on: tuple[str, int] | None = None,
    ) -> None:
        super().__init__(data_reader)
        self.fail_on = fail_on
        self.op_counts: dict[str, int] = {}
        self._seen_audit_keys: set[tuple[str, str, str]] = set()

    def _maybe_fail(self, op_name: str) -> None:
        self.op_counts[op_name] = self.op_counts.get(op_name, 0) + 1
        if self.fail_on == (op_name, self.op_counts[op_name]):
            raise RuntimeError(f"Simulated crash at {op_name} #{self.op_counts[op_name]}")

    def save_audit_batch(self, entries: list[Any]) -> AuditBatchResult:
        self._maybe_fail("save_audit_batch")
        self.call_order.append("save_audit_batch")
        saved = 0
        already = 0
        for e in entries:
            d = e.model_dump() if hasattr(e, "model_dump") else dict(e)
            key = (str(d["entity_type"]), str(d["entity_id"]), str(d["anomaly_type"]))
            if key in self._seen_audit_keys:
                already += 1
            else:
                self._seen_audit_keys.add(key)
                self.saved_audits.append(d)
                saved += 1
        return AuditBatchResult(saved_count=saved, already_present_count=already)

    def bulk_update_movies(self, params: Any) -> Any:
        self._maybe_fail("bulk_update_movies")
        return super().bulk_update_movies(params)

    def bulk_update_reviews(self, params: Any) -> Any:
        self._maybe_fail("bulk_update_reviews")
        return super().bulk_update_reviews(params)

    def repoint_reviews(self, params: Any) -> Any:
        self._maybe_fail("repoint_reviews")
        return super().repoint_reviews(params)

    def delete_entities(self, params: Any) -> Any:
        op = f"delete_{params.entity_type}"
        self._maybe_fail(op)
        return super().delete_entities(params)


class DeterministicFakeLlm:
    def __init__(self, ratings: list[int] | None = None) -> None:
        self.calls: list[list[dict[str, Any]]] = []
        self._ratings = list(ratings) if ratings is not None else [4]
        self._idx = 0

    async def impute_batch(self, reviews: list[dict[str, Any]]) -> list[tuple[str, int, str, str]]:
        self.calls.append(reviews)
        results: list[tuple[str, int, str, str]] = []
        for r in reviews:
            rating = self._ratings[min(self._idx, len(self._ratings) - 1)]
            self._idx += 1
            results.append((str(r.get("_id")), rating, "Justificacion", "llm"))
        return results


def _build_full_dataset() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    movies = [
        {"_id": "m_norm", "title": "The Matrix", "year": "1999", "poster": "http://img/1.jpg"},
        {
            "_id": "m_dup_a",
            "title": "Alien",
            "year": 1979,
            "poster": "http://img/2.jpg",
            "directors": ["Ridley Scott"],
        },
        {"_id": "m_dup_b", "title": "Alien", "year": 1979, "directors": ["Ridley Scott"]},
    ]
    reviews = [
        {
            "_id": "r_norm",
            "movie_id": "m_norm",
            "user_id": "u1",
            "rating": "5",
            "text": "Excelente pelicula clasica",
            "date": "2020-01-01T00:00:00Z",
        },
        {
            "_id": "r_orphan",
            "movie_id": "m_nonexistent",
            "user_id": "u2",
            "rating": 4,
            "text": "Muy buena pero huerfana",
            "date": "2020-01-02T00:00:00Z",
        },
        {
            "_id": "r_trash",
            "movie_id": "m_norm",
            "user_id": "u3",
            "rating": 3,
            "text": "ok",
            "date": "2020-01-03T00:00:00Z",
        },
        {
            "_id": "r_col_1",
            "movie_id": "m_dup_a",
            "user_id": "u_col",
            "rating": 2,
            "text": "Primera opinion repetida",
            "date": "2020-01-04T00:00:00Z",
        },
        {
            "_id": "r_col_2",
            "movie_id": "m_dup_a",
            "user_id": "u_col",
            "rating": 5,
            "text": "Segunda opinion mas reciente",
            "date": "2020-01-05T00:00:00Z",
        },
        {
            "_id": "r_impute",
            "movie_id": "m_norm",
            "user_id": "u4",
            "rating": None,
            "text": "Una obra maestra inolvidable",
            "date": "2020-01-06T00:00:00Z",
        },
    ]
    return movies, reviews


def _audit_keys(audits: list[dict[str, Any]]) -> set[tuple[str, str, str]]:
    return {(str(a["entity_type"]), str(a["entity_id"]), str(a["anomaly_type"])) for a in audits}


def _run_reference_pipeline() -> list[dict[str, Any]]:
    movies, reviews = _build_full_dataset()
    reader = FakeDataReader(movies=movies, reviews=reviews)
    writer = IdempotentFaultyWriter(reader)
    orch = DeterministicFakeLlm()
    pub = FakeEventPublisher()
    pipeline = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    asyncio.run(pipeline.run())
    return writer.saved_audits


class AuditAwareReader(FakeDataReader):
    def __init__(self, movies: list[dict[str, Any]], reviews: list[dict[str, Any]]) -> None:
        super().__init__(movies=movies, reviews=reviews)
        self.writer_ref: IdempotentFaultyWriter | None = None

    def get_audit_details(self, query_params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.writer_ref:
            return {"items": [], "next_cursor": None}
        q = query_params or {}
        anom = q.get("anomaly_type")
        etype = q.get("entity_type")
        items = []
        for a in self.writer_ref.saved_audits:
            raw_anom = a.get("anomaly_type")
            val_anom = raw_anom.value if hasattr(raw_anom, "value") else raw_anom
            if (not anom or str(val_anom) == anom) and (not etype or a.get("entity_type") == etype):
                items.append(a)
        return {"items": items, "next_cursor": None}


def _run_crash_then_recover(
    fail_on: tuple[str, int],
) -> tuple[AuditAwareReader, IdempotentFaultyWriter]:
    movies, reviews = _build_full_dataset()
    reader = AuditAwareReader(movies=copy.deepcopy(movies), reviews=copy.deepcopy(reviews))
    writer = IdempotentFaultyWriter(reader, fail_on=fail_on)
    reader.writer_ref = writer
    orch = DeterministicFakeLlm()
    pub = FakeEventPublisher()

    p1 = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="Simulated crash"):
        asyncio.run(p1.run())

    writer.fail_on = None
    p2 = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    asyncio.run(p2.run())
    return reader, writer


def test_crash_recovery_phase1_normalization() -> None:
    expected = _audit_keys(_run_reference_pipeline())
    _, writer = _run_crash_then_recover(("bulk_update_movies", 1))
    assert _audit_keys(writer.saved_audits) == expected
    assert writer.call_order.index("save_audit_batch") < writer.call_order.index(
        "bulk_update_movies"
    )


def test_phase1_saves_audits_without_write_items(monkeypatch) -> None:
    from flix_common.contracts.audit import AnomalyType, AuditEntry

    movies = [{"_id": "m_only_audit", "title": "Clean", "year": 2020}]
    reader = FakeDataReader(movies=movies, reviews=[])
    writer = IdempotentFaultyWriter(reader)
    orch = DeterministicFakeLlm()
    pub = FakeEventPublisher()

    audit_entry = AuditEntry(
        anomaly_type=AnomalyType.INVALID_YEAR,
        entity_type="movie",
        entity_id="m_only_audit",
        description="Observacion sin escritura",
        before={"year": 2020},
        after={"year": 2020},
    )
    monkeypatch.setattr("pipeline.clean_movie", lambda m: (None, None, [audit_entry]))

    pipeline = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    asyncio.run(pipeline.run())
    assert any(a["entity_id"] == "m_only_audit" for a in writer.saved_audits)


def test_crash_recovery_phase2_deduplication() -> None:
    expected = _audit_keys(_run_reference_pipeline())
    reader, writer = _run_crash_then_recover(("delete_movie", 1))
    assert _audit_keys(writer.saved_audits) == expected
    assert len(reader.movies) == 2
    assert len(reader.reviews) == 3


def test_crash_recovery_phase3_orphan_reviews() -> None:
    expected = _audit_keys(_run_reference_pipeline())
    reader, writer = _run_crash_then_recover(("delete_review", 1))
    assert _audit_keys(writer.saved_audits) == expected
    assert len(reader.movies) == 2
    assert len(reader.reviews) == 3


def test_crash_recovery_phase4_trash_reviews() -> None:
    expected = _audit_keys(_run_reference_pipeline())
    reader, writer = _run_crash_then_recover(("delete_review", 2))
    assert _audit_keys(writer.saved_audits) == expected
    assert len(reader.movies) == 2
    assert len(reader.reviews) == 3


def test_crash_recovery_phase5_vote_collisions() -> None:
    expected = _audit_keys(_run_reference_pipeline())
    reader, writer = _run_crash_then_recover(("delete_review", 3))
    assert _audit_keys(writer.saved_audits) == expected
    assert len(reader.movies) == 2
    assert len(reader.reviews) == 3


def test_crash_recovery_phase6_semantic_imputation() -> None:
    expected = _audit_keys(_run_reference_pipeline())
    reader, writer = _run_crash_then_recover(("bulk_update_reviews", 2))
    assert _audit_keys(writer.saved_audits) == expected
    rev = next(r for r in reader.reviews if r["_id"] == "r_impute")
    assert rev["rating"] == 4


def test_phase6_resumes_without_calling_llm_again_and_keeps_rating() -> None:
    movies, reviews = _build_full_dataset()
    reader = AuditAwareReader(movies=copy.deepcopy(movies), reviews=copy.deepcopy(reviews))
    writer = IdempotentFaultyWriter(reader, fail_on=("bulk_update_reviews", 2))
    reader.writer_ref = writer
    orch = DeterministicFakeLlm(ratings=[5, 1])
    pub = FakeEventPublisher()

    p1 = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="Simulated crash"):
        asyncio.run(p1.run())
    assert len(orch.calls) == 1

    writer.fail_on = None
    p2 = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    asyncio.run(p2.run())

    assert len(orch.calls) == 1
    rev = next(r for r in reader.reviews if r["_id"] == "r_impute")
    assert rev["rating"] == 5


def test_phase6_unresolvable_not_resent_to_llm_on_resume() -> None:
    movies = [{"_id": "m1", "title": "Film", "year": 2020}]
    reviews = [
        {
            "_id": "r_unres",
            "movie_id": "m1",
            "user_id": "u1",
            "rating": None,
            "text": "Texto descriptivo sin señal",
            "date": "2020-01-01T00:00:00Z",
        }
    ]

    class UnresolvableLlm:
        def __init__(self) -> None:
            self.calls = 0

        async def impute_batch(
            self, chunk: list[dict[str, Any]]
        ) -> list[tuple[str, None, str, str]]:
            self.calls += 1
            return [(str(chunk[0]["_id"]), None, "No resoluble", "fallback")]

    reader = AuditAwareReader(movies=movies, reviews=reviews)
    writer = IdempotentFaultyWriter(reader)
    reader.writer_ref = writer
    orch = UnresolvableLlm()
    pub = FakeEventPublisher()

    p1 = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    asyncio.run(p1.run())
    assert orch.calls == 1

    reader.curation_state = {"completed": False, "phase": "5_vote_collisions"}
    p2 = CleaningPipeline(reader, writer, orch, pub)  # type: ignore[arg-type]
    asyncio.run(p2.run())
    assert orch.calls == 1
    assert reader.reviews[0]["rating"] is None
