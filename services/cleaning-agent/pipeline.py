"""Orquestador principal del pipeline de curación por fases en orden óptimo."""

import asyncio
import time
from datetime import UTC, datetime
from typing import Any

from events import LifecycleEventPublisher
from flix_common.client import DataReaderClient, DataWriterClient
from flix_common.contracts.audit import (
    AnomalyType,
    AuditEntry,
    CurationState,
)
from flix_common.contracts.data_reader import (
    MAX_BATCH_SIZE,
    ROUTE_REVIEWS,
    PaginationParams,
)
from flix_common.contracts.data_writer import (
    BulkUpdateMovieItem,
    BulkUpdateMoviesParams,
    BulkUpdateReviewItem,
    BulkUpdateReviewsParams,
    DeleteEntitiesParams,
    MovieRepointMapping,
    RepointReviewsParams,
    ReviewUpdateFields,
)
from flix_common.logger import setup_logger
from llm_orchestrator import LlmImputationOrchestrator
from rules.deduplication import deduplicate_movies
from rules.integrity import find_orphan_reviews, resolve_vote_collisions
from rules.movies import clean_movie
from rules.reviews import clean_review_deterministic, is_trash_review

logger = setup_logger("cleaning-pipeline")


class CleaningPipeline:
    """Ejecuta secuencialmente las fases de saneamiento e integridad con warm start."""

    def __init__(
        self,
        data_reader: DataReaderClient,
        data_writer: DataWriterClient,
        llm_orchestrator: LlmImputationOrchestrator,
        event_publisher: LifecycleEventPublisher,
        llm_batch_size: int = 20,
    ) -> None:
        self.reader = data_reader
        self.writer = data_writer
        self.orchestrator = llm_orchestrator
        self.publisher = event_publisher
        self.llm_batch_size = llm_batch_size
        self.total_audits_count = 0

    async def _save_audits_in_batches(self, audits: list[AuditEntry]) -> None:
        """Persiste registros de auditoría en lotes acotados fuera del event loop (R5)."""
        if not audits:
            return
        for i in range(0, len(audits), MAX_BATCH_SIZE):
            chunk = audits[i : i + MAX_BATCH_SIZE]
            await asyncio.to_thread(self.writer.save_audit_batch, chunk)
            self.total_audits_count += len(chunk)

    def _fetch_all_movies_sync(self) -> list[dict[str, Any]]:
        """Recupera todas las películas mediante paginación transparente."""
        movies: list[dict[str, Any]] = []
        page = 1
        page_size = MAX_BATCH_SIZE
        while True:
            resp = self.reader.get_movies(
                pagination=PaginationParams(page=page, page_size=page_size)
            )
            batch = resp.get("items", []) if isinstance(resp, dict) else (resp or [])
            if not batch:
                break
            movies.extend(batch)
            if len(batch) < page_size:
                break
            page += 1
        return movies

    async def _fetch_all_movies(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._fetch_all_movies_sync)

    def _fetch_all_reviews_sync(self) -> list[dict[str, Any]]:
        """Recupera todas las reseñas mediante paginación transparente por cursor."""
        reviews: list[dict[str, Any]] = []
        cursor = None
        while True:
            query_params: dict[str, Any] = {"limit": MAX_BATCH_SIZE}
            if cursor:
                query_params["after"] = cursor
            resp = self.reader._request("GET", ROUTE_REVIEWS, query_params=query_params)
            batch = resp.get("items", []) if isinstance(resp, dict) else (resp or [])
            if not batch:
                break
            reviews.extend(batch)
            cursor = resp.get("next_cursor") if isinstance(resp, dict) else None
            if not cursor:
                break
        return reviews

    async def _fetch_all_reviews(self) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._fetch_all_reviews_sync)

    def _fetch_existing_imputation_decisions_sync(self) -> dict[str, int | float | None]:
        """Recupera decisiones previas de imputación desde audit_log para reanudar fase 6."""
        decisions: dict[str, int | float | None] = {}
        get_details = getattr(self.reader, "get_audit_details", None)
        if not callable(get_details):
            return decisions

        for anomaly_val in (
            AnomalyType.IMPUTED_RATING.value,
            AnomalyType.UNRESOLVABLE_RATING.value,
        ):
            cursor: str | None = None
            while True:
                q_params: dict[str, Any] = {
                    "anomaly_type": anomaly_val,
                    "entity_type": "review",
                    "limit": MAX_BATCH_SIZE,
                }
                if cursor:
                    q_params["after"] = cursor
                resp = get_details(query_params=q_params)
                batch = resp.get("items", []) if isinstance(resp, dict) else []
                next_cursor = resp.get("next_cursor") if isinstance(resp, dict) else None
                for item in batch:
                    if not isinstance(item, dict):
                        continue
                    eid = str(item.get("entity_id") or "").strip()
                    if not eid:
                        continue
                    if anomaly_val == AnomalyType.IMPUTED_RATING.value:
                        after = item.get("after") or {}
                        rating = after.get("rating") if isinstance(after, dict) else None
                        if rating is not None:
                            decisions[eid] = rating
                    else:
                        decisions[eid] = None
                if not next_cursor or not batch:
                    break
                cursor = next_cursor

        return decisions

    async def run(self) -> dict[str, Any]:
        """Ejecuta el ciclo de vida completo de curación."""
        logger.info("Iniciando verificación de estado de curación...")

        # 0. Warm Start (§4.B): si ya está completada, finaliza inmediatamente
        existing_state = await asyncio.to_thread(self.reader.get_curation_state)
        if existing_state and existing_state.get("completed") is True:
            metrics = existing_state.get("metrics", {})
            total_movies = metrics.get(
                "total_movies_cleaned",
                await asyncio.to_thread(self.reader.count_movies),
            )
            total_reviews = metrics.get(
                "total_reviews_cleaned",
                await asyncio.to_thread(self.reader.count_reviews),
            )
            logger.info("Warm start detectado: el catálogo ya se encuentra curado y consolidado.")
            await self.publisher.publish_done(
                total_movies_cleaned=total_movies,
                total_reviews_cleaned=total_reviews,
                duration_s=0.0,
            )
            return existing_state

        # Checkpoints por fase (FIX-R5)
        last_phase = existing_state.get("phase") if existing_state else None
        checkpoint_phases = [
            "1_normalization",
            "2_deduplication",
            "3_orphan_reviews",
            "4_trash_reviews",
            "5_vote_collisions",
            "6_semantic_imputation",
        ]

        def is_phase_done(phase_name: str) -> bool:
            if not last_phase or last_phase not in checkpoint_phases:
                return False
            return checkpoint_phases.index(last_phase) >= checkpoint_phases.index(phase_name)

        if existing_state and existing_state.get("started_at"):
            try:
                raw_started = existing_state["started_at"]
                if isinstance(raw_started, datetime):
                    started_at = raw_started
                else:
                    started_at = datetime.fromisoformat(str(raw_started).replace("Z", "+00:00"))
            except Exception:
                started_at = datetime.now(UTC)
        else:
            started_at = datetime.now(UTC)

        start_time_s = time.time()
        if not last_phase or last_phase == "started":
            await asyncio.to_thread(
                self.writer.update_curation_state,
                CurationState(
                    completed=False,
                    phase="started",
                    started_at=started_at,
                    metrics={},
                ),
            )

        # -------------------------------------------------------------------
        # Fase 1: Normalización de películas y reseñas
        # -------------------------------------------------------------------
        if is_phase_done("1_normalization"):
            logger.info("Fase 1 ya completada según checkpoint previo; omitiendo.")
        else:
            logger.info(
                "Fase 1: Saneamiento y normalización determinística de películas y reseñas..."
            )
            await self.publisher.publish_progress("1_normalization", 10.0, "Normalizando metadatos")

            raw_movies = await self._fetch_all_movies()
            movie_items: list[BulkUpdateMovieItem] = []
            movie_audits: list[AuditEntry] = []

            for m in raw_movies:
                clean_fields, unset_fields, audits = clean_movie(m)
                movie_audits.extend(audits)
                if clean_fields is not None:
                    m_id = str(m.get("_id") or m.get("id"))
                    movie_items.append(
                        BulkUpdateMovieItem(
                            id=m_id,
                            set=clean_fields,
                            unset=unset_fields,
                        )
                    )

            if movie_audits:
                await self._save_audits_in_batches(movie_audits)
            if movie_items:
                for i in range(0, len(movie_items), MAX_BATCH_SIZE):
                    chunk = movie_items[i : i + MAX_BATCH_SIZE]
                    await asyncio.to_thread(
                        self.writer.bulk_update_movies,
                        BulkUpdateMoviesParams(items=chunk),
                    )

            raw_reviews = await self._fetch_all_reviews()
            review_items: list[BulkUpdateReviewItem] = []
            review_audits: list[AuditEntry] = []

            for r in raw_reviews:
                clean_fields, unset_fields, audits, _is_trash = clean_review_deterministic(r)
                review_audits.extend(audits)
                if clean_fields is not None or unset_fields:
                    r_id = str(r.get("_id") or r.get("id"))
                    review_items.append(
                        BulkUpdateReviewItem(
                            id=r_id,
                            set=clean_fields,
                            unset=unset_fields,
                        )
                    )

            if review_audits:
                await self._save_audits_in_batches(review_audits)
            if review_items:
                for i in range(0, len(review_items), MAX_BATCH_SIZE):
                    chunk = review_items[i : i + MAX_BATCH_SIZE]
                    await asyncio.to_thread(
                        self.writer.bulk_update_reviews,
                        BulkUpdateReviewsParams(items=chunk),
                    )

            await asyncio.to_thread(
                self.writer.update_curation_state,
                CurationState(
                    completed=False,
                    phase="1_normalization",
                    started_at=started_at,
                    metrics={},
                ),
            )

        # -------------------------------------------------------------------
        # Fase 2: Deduplicación de películas y reapuntado de reseñas
        # -------------------------------------------------------------------
        if is_phase_done("2_deduplication"):
            logger.info("Fase 2 ya completada según checkpoint previo; omitiendo.")
        else:
            logger.info("Fase 2: Deduplicación canónica de películas y reapuntado referencial...")
            await self.publisher.publish_progress("2_deduplication", 25.0, "Deduplicando películas")

            current_movies = await self._fetch_all_movies()
            canonical_map, dup_ids, dup_audits = deduplicate_movies(current_movies)

            if dup_audits:
                await self._save_audits_in_batches(dup_audits)

            if canonical_map:
                mappings = [
                    MovieRepointMapping(old_movie_id=old_id, canonical_movie_id=canon_id)
                    for old_id, canon_id in canonical_map.items()
                ]
                for i in range(0, len(mappings), MAX_BATCH_SIZE):
                    chunk_maps = mappings[i : i + MAX_BATCH_SIZE]
                    await asyncio.to_thread(
                        self.writer.repoint_reviews,
                        RepointReviewsParams(mappings=chunk_maps),
                    )

                for i in range(0, len(dup_ids), MAX_BATCH_SIZE):
                    chunk_ids = dup_ids[i : i + MAX_BATCH_SIZE]
                    await asyncio.to_thread(
                        self.writer.delete_entities,
                        DeleteEntitiesParams(entity_type="movie", ids=chunk_ids),
                    )

            await asyncio.to_thread(
                self.writer.update_curation_state,
                CurationState(
                    completed=False,
                    phase="2_deduplication",
                    started_at=started_at,
                    metrics={},
                ),
            )

        # -------------------------------------------------------------------
        # Fase 3: Depuración de reseñas huérfanas
        # -------------------------------------------------------------------
        if is_phase_done("3_orphan_reviews"):
            logger.info("Fase 3 ya completada según checkpoint previo; omitiendo.")
        else:
            logger.info("Fase 3: Depuración de reseñas huérfanas...")
            await self.publisher.publish_progress("3_orphan_reviews", 40.0, "Depurando huérfanas")

            all_movies = await self._fetch_all_movies()
            valid_movie_ids = {str(m.get("_id") or m.get("id")) for m in all_movies}
            current_reviews = await self._fetch_all_reviews()
            _, orphan_ids, orphan_audits = find_orphan_reviews(current_reviews, valid_movie_ids)

            if orphan_audits:
                await self._save_audits_in_batches(orphan_audits)

            if orphan_ids:
                for i in range(0, len(orphan_ids), MAX_BATCH_SIZE):
                    chunk_orphans = orphan_ids[i : i + MAX_BATCH_SIZE]
                    await asyncio.to_thread(
                        self.writer.delete_entities,
                        DeleteEntitiesParams(entity_type="review", ids=chunk_orphans),
                    )

            await asyncio.to_thread(
                self.writer.update_curation_state,
                CurationState(
                    completed=False,
                    phase="3_orphan_reviews",
                    started_at=started_at,
                    metrics={},
                ),
            )

        # -------------------------------------------------------------------
        # Fase 4: Depuración de reseñas basura
        # -------------------------------------------------------------------
        if is_phase_done("4_trash_reviews"):
            logger.info("Fase 4 ya completada según checkpoint previo; omitiendo.")
        else:
            logger.info("Fase 4: Depuración de reseñas basura sin contenido...")
            await self.publisher.publish_progress(
                "4_trash_reviews", 55.0, "Depurando comentarios basura"
            )

            surviving_reviews = await self._fetch_all_reviews()
            trash_ids: list[str] = []
            trash_audits: list[AuditEntry] = []

            for r in surviving_reviews:
                comment_text = r.get("text") or r.get("comment")
                if is_trash_review(comment_text):
                    r_id = str(r.get("_id") or r.get("id"))
                    trash_ids.append(r_id)
                    trash_audits.append(
                        AuditEntry(
                            anomaly_type=AnomalyType.TRASH_REVIEW,
                            entity_type="review",
                            entity_id=r_id,
                            description="Comentario basura o sin contenido relevante, descartado.",
                            before={"text": r.get("text") or r.get("comment")},
                            after=None,
                        )
                    )

            if trash_audits:
                await self._save_audits_in_batches(trash_audits)

            if trash_ids:
                for i in range(0, len(trash_ids), MAX_BATCH_SIZE):
                    chunk_trash = trash_ids[i : i + MAX_BATCH_SIZE]
                    await asyncio.to_thread(
                        self.writer.delete_entities,
                        DeleteEntitiesParams(entity_type="review", ids=chunk_trash),
                    )

            await asyncio.to_thread(
                self.writer.update_curation_state,
                CurationState(
                    completed=False,
                    phase="4_trash_reviews",
                    started_at=started_at,
                    metrics={},
                ),
            )

        # -------------------------------------------------------------------
        # Fase 5: Resolución de colisiones de votos
        # -------------------------------------------------------------------
        if is_phase_done("5_vote_collisions"):
            logger.info("Fase 5 ya completada según checkpoint previo; omitiendo.")
        else:
            logger.info("Fase 5: Resolución determinística de colisiones de votos...")
            await self.publisher.publish_progress(
                "5_vote_collisions", 70.0, "Resolviendo votos duplicados"
            )

            valid_reviews = await self._fetch_all_reviews()
            _, collision_ids, collision_audits = resolve_vote_collisions(valid_reviews)

            if collision_audits:
                await self._save_audits_in_batches(collision_audits)

            if collision_ids:
                for i in range(0, len(collision_ids), MAX_BATCH_SIZE):
                    chunk_cols = collision_ids[i : i + MAX_BATCH_SIZE]
                    await asyncio.to_thread(
                        self.writer.delete_entities,
                        DeleteEntitiesParams(entity_type="review", ids=chunk_cols),
                    )

            await asyncio.to_thread(
                self.writer.update_curation_state,
                CurationState(
                    completed=False,
                    phase="5_vote_collisions",
                    started_at=started_at,
                    metrics={},
                ),
            )

        # -------------------------------------------------------------------
        # Fase 6: Imputación semántica (LLM + Fallback léxico)
        # -------------------------------------------------------------------
        if is_phase_done("6_semantic_imputation"):
            logger.info("Fase 6 ya completada según checkpoint previo; omitiendo.")
        else:
            logger.info("Fase 6: Imputación semántica y fallback de calificaciones...")
            await self.publisher.publish_progress(
                "6_semantic_imputation", 85.0, "Imputando ratings faltantes"
            )

            active_reviews = await self._fetch_all_reviews()
            pending_imputation: list[dict[str, Any]] = [
                r
                for r in active_reviews
                if r.get("rating") is None or not (1 <= r.get("rating", 0) <= 5)
            ]

            if pending_imputation:
                existing_decisions = await asyncio.to_thread(
                    self._fetch_existing_imputation_decisions_sync
                )
                already_decided_updates: list[BulkUpdateReviewItem] = []
                remaining_imputation: list[dict[str, Any]] = []

                for r in pending_imputation:
                    rev_id = str(r.get("_id") or r.get("id"))
                    if rev_id in existing_decisions:
                        decided_rating = existing_decisions[rev_id]
                        if decided_rating is not None:
                            already_decided_updates.append(
                                BulkUpdateReviewItem(
                                    id=rev_id,
                                    set=ReviewUpdateFields(rating=decided_rating),
                                )
                            )
                    else:
                        remaining_imputation.append(r)

                if already_decided_updates:
                    for i in range(0, len(already_decided_updates), MAX_BATCH_SIZE):
                        chunk_upd = already_decided_updates[i : i + MAX_BATCH_SIZE]
                        await asyncio.to_thread(
                            self.writer.bulk_update_reviews,
                            BulkUpdateReviewsParams(items=chunk_upd),
                        )

                if remaining_imputation:
                    all_movies = await self._fetch_all_movies()
                    movie_titles_map = {
                        str(m.get("_id") or m.get("id")): m.get("title") for m in all_movies
                    }
                    for r in remaining_imputation:
                        m_id = str(r.get("movie_id"))
                        r["movie_title"] = movie_titles_map.get(m_id, "")

                    chunks = [
                        remaining_imputation[i : i + self.llm_batch_size]
                        for i in range(0, len(remaining_imputation), self.llm_batch_size)
                    ]
                    if hasattr(self.orchestrator, "impute_batches"):
                        all_batch_results = await self.orchestrator.impute_batches(chunks)
                    else:
                        all_batch_results = [
                            await self.orchestrator.impute_batch(chunk) for chunk in chunks
                        ]

                    for imputation_results in all_batch_results:

                        impute_audits: list[AuditEntry] = []
                        impute_items: list[BulkUpdateReviewItem] = []

                        for rev_id, rating, just, method in imputation_results:
                            if rating is not None:
                                desc = (
                                    f"Rating imputado semánticamente por LLM ({method}): {rating}"
                                    if method == "llm"
                                    else (
                                        f"Rating imputado por clasificador léxico de contingencia "
                                        f"({method}): {rating}"
                                    )
                                )
                                impute_audits.append(
                                    AuditEntry(
                                        anomaly_type=AnomalyType.IMPUTED_RATING,
                                        entity_type="review",
                                        entity_id=rev_id,
                                        description=desc,
                                        before={"rating": None},
                                        after={"rating": rating},
                                        llm_justification=just,
                                        imputation_method=method,
                                        llm_provider=(
                                            getattr(self.orchestrator, "last_provider", None)
                                            if method == "llm"
                                            else None
                                        ),
                                        llm_model=(
                                            getattr(self.orchestrator, "last_model", None)
                                            if method == "llm"
                                            else None
                                        ),
                                    )
                                )
                                impute_items.append(
                                    BulkUpdateReviewItem(
                                        id=rev_id,
                                        set=ReviewUpdateFields(rating=rating),
                                    )
                                )
                            else:
                                impute_audits.append(
                                    AuditEntry(
                                        anomaly_type=AnomalyType.UNRESOLVABLE_RATING,
                                        entity_type="review",
                                        entity_id=rev_id,
                                        description=(
                                        "Reseña con rating no resoluble tras evaluación"
                                    ),
                                        before={"rating": None},
                                        after={"rating": None},
                                        llm_justification=just,
                                        imputation_method=method,
                                    )
                                )

                        if impute_audits:
                            await self._save_audits_in_batches(impute_audits)
                        if impute_items:
                            await asyncio.to_thread(
                                self.writer.bulk_update_reviews,
                                BulkUpdateReviewsParams(items=impute_items),
                            )

            await asyncio.to_thread(
                self.writer.update_curation_state,
                CurationState(
                    completed=False,
                    phase="6_semantic_imputation",
                    started_at=started_at,
                    metrics={},
                ),
            )

        # -------------------------------------------------------------------
        # Fase 7: Cierre de curación, métricas macro y notificación
        # -------------------------------------------------------------------
        logger.info("Fase 7: Consolidación final y emisión de eventos de finalización...")
        completed_at = datetime.now(UTC)
        duration_s = max(0.01, time.time() - start_time_s)
        final_movies_count = await asyncio.to_thread(self.reader.count_movies)
        final_reviews_count = await asyncio.to_thread(self.reader.count_reviews)

        # Obtener total de anomalías auditadas directamente de db.audit_log (FIX-R7)
        total_anomalies = self.total_audits_count
        try:
            audit_summary = await asyncio.to_thread(self.reader.get_audit_summary)
            if isinstance(audit_summary, dict) and "total_anomalies" in audit_summary:
                total_anomalies = int(audit_summary["total_anomalies"])
        except Exception as e:
            logger.warning(
                f"No se pudo consultar el total de anomalías desde audit_summary ({e}); "
                f"usando contador en memoria ({self.total_audits_count})"
            )

        final_state = CurationState(
            completed=True,
            phase="completed",
            started_at=started_at,
            completed_at=completed_at,
            metrics={
                "total_movies_cleaned": final_movies_count,
                "total_reviews_cleaned": final_reviews_count,
                "total_anomalies_audited": total_anomalies,
            },
        )
        await asyncio.to_thread(self.writer.update_curation_state, final_state)

        await self.publisher.publish_done(
            total_movies_cleaned=final_movies_count,
            total_reviews_cleaned=final_reviews_count,
            duration_s=duration_s,
        )
        await self.publisher.publish_progress("7_completed", 100.0, "Curación finalizada con éxito")

        logger.info(
            f"Curación completada exitosamente en {duration_s:.2f}s: "
            f"{final_movies_count} películas, {final_reviews_count} reseñas saneadas."
        )
        return final_state.model_dump()
