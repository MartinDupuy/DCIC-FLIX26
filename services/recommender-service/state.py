import asyncio
import os
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from artifact_store import ArtifactStore, build_fingerprint
from content_index import ContentIndex
from domain import Movie, Review
from flix_common.logger import setup_logger
from fusion import DEFAULT_W_SVD
from loader import DataLoader
from neighbors import NeighborsIndex
from popularity import PopularityIndex
from svd_model import SVDCollaborativeModel
from user_recommender import UserRecommenderIndex

logger = setup_logger("recommender-service.state")

DEFAULT_RECOVERY_MAX_CYCLES = int(os.getenv("RECOMMENDER_RECOVERY_MAX_CYCLES", "5"))
DEFAULT_RECOVERY_BASE_DELAY_S = float(os.getenv("RECOMMENDER_RECOVERY_BASE_DELAY_S", "5.0"))
DEFAULT_RECOVERY_MAX_DELAY_S = float(os.getenv("RECOMMENDER_RECOVERY_MAX_DELAY_S", "60.0"))


class RecommenderStatus(StrEnum):
    WAITING = "waiting"
    BUILDING = "building"
    READY = "ready"
    FAILED = "failed"


class RecommenderState:
    """Coordinador del ciclo de vida y almacenamiento en memoria del recomendador."""

    def __init__(
        self,
        loader: DataLoader | None = None,
        publisher: Any = None,
        max_retries: int = 3,
        w_svd: float = DEFAULT_W_SVD,
        recovery_max_cycles: int = DEFAULT_RECOVERY_MAX_CYCLES,
        recovery_base_delay_s: float = DEFAULT_RECOVERY_BASE_DELAY_S,
        recovery_max_delay_s: float = DEFAULT_RECOVERY_MAX_DELAY_S,
        artifact_store: ArtifactStore | None = None,
    ) -> None:
        self.loader = loader or DataLoader()
        self.publisher = publisher
        self.artifact_store = artifact_store or ArtifactStore()
        self.loaded_from_artifacts: bool = False
        self.max_retries = max_retries
        self.w_svd = w_svd
        self.recovery_max_cycles = recovery_max_cycles
        self.recovery_base_delay_s = recovery_base_delay_s
        self.recovery_max_delay_s = recovery_max_delay_s
        self.status = RecommenderStatus.WAITING
        self.movies: list[Movie] = []
        self.reviews: list[Review] = []
        self.movies_count: int = 0
        self.reviews_count: int = 0
        self.users_count: int = 0
        self.indexing_duration_s: float = 0.0
        self.content_index: ContentIndex | None = None
        self.neighbors_index: NeighborsIndex | None = None
        self.popularity_index: PopularityIndex | None = None
        self.svd_model: SVDCollaborativeModel | None = None
        self.user_recommender_index: UserRecommenderIndex | None = None
        self.data_version: str | None = None
        self.last_loaded_at: datetime | None = None
        self.recovery_attempts: int = 0
        self.last_error: str | None = None
        self.last_trigger_source: str = "startup"
        self.last_requested_data_version: str | None = None
        self._stop_recovery: bool = False
        self._seen_event_ids: deque[str] = deque(maxlen=10_000)
        self._seen_event_id_set: set[str] = set()
        self._lock = asyncio.Lock()

    @property
    def is_locked(self) -> bool:
        return self._lock.locked()

    async def trigger_indexing(
        self,
        trigger_source: str = "startup",
        data_version: str | None = None,
    ) -> bool:
        """Punto de entrada único idempotente y protegido contra concurrencia."""
        if self._lock.locked():
            logger.info(
                f"Indexado en ejecución, descartando disparo desde '{trigger_source}'."
            )
            return False

        async with self._lock:
            # 1. Idempotencia: si ya está READY con la misma data_version, reemitir evento
            if (
                self.status == RecommenderStatus.READY
                and data_version is not None
                and self.data_version == data_version
            ):
                logger.info(
                    f"Datos ya indexados para versión '{data_version}'. "
                    "Omitiendo reconstrucción y reemitiendo evento de listo."
                )
                if self.publisher is not None:
                    try:
                        await self.publisher.publish_ready(
                            total_movies=self.movies_count,
                            total_users=self.users_count,
                            indexing_duration_s=self.indexing_duration_s,
                            data_version=self.data_version,
                        )
                    except Exception as pub_err:
                        logger.warning(f"Error al reemitir recommender.ready: {pub_err}")
                return True

            # Si ya se encuentra en construcción activa
            if self.status == RecommenderStatus.BUILDING:
                return False

            self.status = RecommenderStatus.BUILDING
            self.last_trigger_source = trigger_source
            self.last_requested_data_version = data_version
            logger.info(
                f"Transición a estado 'building'. Disparado por: '{trigger_source}'."
            )

            start_t = time.perf_counter()
            last_error: Exception | None = None

            for attempt in range(1, self.max_retries + 1):
                try:
                    # Carga en hilo secundario para no bloquear el bucle de eventos
                    movies, reviews = await asyncio.to_thread(self.loader.load_all)
                    self.movies = movies
                    self.reviews = reviews
                    self.movies_count = len(movies)
                    self.reviews_count = len(reviews)
                    self.data_version = data_version
                    self.last_loaded_at = datetime.now(timezone.utc)
                    logger.info(
                        f"Carga en memoria finalizada: {self.movies_count} films, "
                        f"{self.reviews_count} reviews."
                    )

                    fingerprint = build_fingerprint(
                        data_version=data_version,
                        movies_count=self.movies_count,
                        reviews_count=self.reviews_count,
                        w_svd=self.w_svd,
                    )
                    loaded_artifacts = None
                    if self.w_svd == 0.0 and movies:
                        loaded_artifacts = await asyncio.to_thread(
                            self.artifact_store.load, fingerprint, movies, reviews
                        )

                    if loaded_artifacts is not None:
                        (
                            content_index,
                            neighbors_index,
                            popularity_index,
                            user_recommender_index,
                        ) = loaded_artifacts
                        self.content_index = content_index
                        self.neighbors_index = neighbors_index
                        self.popularity_index = popularity_index
                        self.svd_model = None
                        self.user_recommender_index = user_recommender_index
                        self.users_count = user_recommender_index.user_count
                        self.indexing_duration_s = time.perf_counter() - start_t
                        self.loaded_from_artifacts = True
                        self.recovery_attempts = 0
                        self.last_error = None
                        logger.info(
                            f"Warm start del recomendador: artefactos cargados desde disco "
                            f"sin reconstruir índices en {self.indexing_duration_s:.3f}s."
                        )
                    else:
                        # Construcción del índice de contenido TF-IDF
                        content_index = await asyncio.to_thread(ContentIndex, movies)
                        self.content_index = content_index

                        # Precálculo de vecinos más similares por película (top-K)
                        neighbors_index = await asyncio.to_thread(NeighborsIndex, content_index)
                        self.neighbors_index = neighbors_index

                        # Precálculo del índice de popularidad bayesiana (cold start)
                        popularity_index = await asyncio.to_thread(PopularityIndex, movies)
                        self.popularity_index = popularity_index

                        # Precálculo condicional del modelo colaborativo PureSVD
                        svd_model: SVDCollaborativeModel | None = None
                        if self.w_svd > 0.0:
                            def _fit_svd() -> SVDCollaborativeModel:
                                m = SVDCollaborativeModel(
                                    variant="binarized", n_factors=10, random_state=42
                                )
                                m.fit(movies, reviews)
                                return m

                            svd_model = await asyncio.to_thread(_fit_svd)
                        else:
                            logger.info(
                                "Omitiendo entrenamiento de PureSVD en arranque (w_svd=0.0)."
                            )
                        self.svd_model = svd_model

                        # Precálculo de recomendaciones personalizadas por usuario con explicaciones
                        user_recommender_index = await asyncio.to_thread(
                            lambda: UserRecommenderIndex(
                                content_index,
                                popularity_index,
                                reviews,
                                svd_model=svd_model,
                                w_svd=self.w_svd,
                            )
                        )
                        self.user_recommender_index = user_recommender_index
                        self.users_count = user_recommender_index.user_count
                        self.indexing_duration_s = time.perf_counter() - start_t
                        self.loaded_from_artifacts = False
                        self.recovery_attempts = 0
                        self.last_error = None

                        if self.w_svd == 0.0 and content_index.matrix is not None:
                            try:
                                await asyncio.to_thread(
                                    self.artifact_store.save,
                                    fingerprint,
                                    content_index,
                                    neighbors_index,
                                    popularity_index,
                                    user_recommender_index,
                                )
                            except Exception as save_err:
                                logger.warning(
                                    f"No se pudieron persistir artefactos en disco: {save_err}"
                                )
                    self.status = RecommenderStatus.READY
                    logger.info(
                        f"Índices de recomendación construidos exitosamente en "
                        f"{self.indexing_duration_s:.3f}s ({self.movies_count} películas, "
                        f"{self.users_count} usuarios). Estado: 'ready'."
                    )

                    # Emitir evento recommender.ready sobre system.events
                    if self.publisher is not None:
                        try:
                            await self.publisher.publish_ready(
                                total_movies=self.movies_count,
                                total_users=self.users_count,
                                indexing_duration_s=self.indexing_duration_s,
                                data_version=self.data_version,
                            )
                        except Exception as pub_err:
                            logger.error(f"Fallo al publicar recommender.ready: {pub_err}")

                    return True
                except Exception as e:
                    last_error = e
                    logger.warning(
                        f"Fallo en construcción (intento {attempt}/{self.max_retries}): {e}"
                    )
                    if attempt < self.max_retries:
                        await asyncio.sleep(0.1 * attempt)

            # Reintentos agotados: transición a FAILED
            self.status = RecommenderStatus.FAILED
            self.last_error = str(last_error)[:200] if last_error is not None else None
            logger.error(
                f"Fallo crítico definitivo en construcción de recomendador tras "
                f"{self.max_retries} intentos: {last_error}. Transición a estado 'failed'."
            )
            return False

    def stop_recovery(self) -> None:
        """Detiene el supervisor de recuperación en segundo plano."""
        self._stop_recovery = True

    async def supervise_recovery(
        self,
        poll_interval_s: float = 1.0,
        on_exhausted: Callable[[], None] | None = None,
    ) -> None:
        """Supervisa el estado FAILED y reintenta la indexación con backoff exponencial."""
        exit_fn = on_exhausted or (lambda: os._exit(1))
        while not self._stop_recovery:
            if self.status == RecommenderStatus.FAILED:
                if self.recovery_attempts >= self.recovery_max_cycles:
                    logger.critical(
                        f"Recuperación agotada tras {self.recovery_attempts} ciclos en estado "
                        "'failed'. Saliendo del proceso para reinicio controlado."
                    )
                    exit_fn()
                    return

                delay = min(
                    self.recovery_base_delay_s * (2**self.recovery_attempts),
                    self.recovery_max_delay_s,
                )
                self.recovery_attempts += 1
                logger.warning(
                    f"Estado 'failed' detectado; reintento de recuperación "
                    f"{self.recovery_attempts}/{self.recovery_max_cycles} en {delay:.1f}s..."
                )
                await asyncio.sleep(delay)
                if self._stop_recovery or self.status != RecommenderStatus.FAILED:
                    continue
                await self.trigger_indexing(
                    trigger_source=f"recovery:{self.last_trigger_source}",
                    data_version=self.last_requested_data_version,
                )
            else:
                await asyncio.sleep(poll_interval_s)

    async def apply_review_persisted(
        self,
        event_id: str | None,
        user_id: str | None,
        movie_id: str | None,
        rating: int | None,
        review_id: str | None = None,
    ) -> bool:
        """Actualiza incrementalmente el perfil de un usuario ante review.persisted (F4)."""
        if not user_id or not movie_id or rating is None:
            return False

        async with self._lock:
            if event_id:
                if event_id in self._seen_event_id_set:
                    logger.debug(f"Evento review.persisted duplicado ignorado: {event_id}")
                    return False
                if (
                    self._seen_event_ids.maxlen is not None
                    and len(self._seen_event_ids) == self._seen_event_ids.maxlen
                ):
                    evicted = self._seen_event_ids[0]
                    self._seen_event_id_set.discard(evicted)
                self._seen_event_ids.append(event_id)
                self._seen_event_id_set.add(event_id)

            if self.status != RecommenderStatus.READY or self.user_recommender_index is None:
                return False

            updated = await asyncio.to_thread(
                self.user_recommender_index.update_user_incremental,
                user_id,
                movie_id,
                int(rating),
                review_id,
            )
            if not updated:
                return False

            self.reviews = self.user_recommender_index.reviews
            self.reviews_count = len(self.reviews)
            self.users_count = self.user_recommender_index.user_count

            if (
                self.w_svd == 0.0
                and self.content_index is not None
                and self.neighbors_index is not None
                and self.popularity_index is not None
                and self.content_index.matrix is not None
            ):
                fp = build_fingerprint(
                    data_version=self.data_version,
                    movies_count=self.movies_count,
                    reviews_count=self.reviews_count,
                    w_svd=self.w_svd,
                )
                try:
                    await asyncio.to_thread(
                        self.artifact_store.save,
                        fp,
                        self.content_index,
                        self.neighbors_index,
                        self.popularity_index,
                        self.user_recommender_index,
                    )
                except Exception as save_err:
                    logger.warning(f"No se pudo actualizar artefacto incremental: {save_err}")

            logger.info(
                f"Perfil incremental actualizado para usuario '{user_id}' "
                f"(película={movie_id}, rating={rating})."
            )
            return True
