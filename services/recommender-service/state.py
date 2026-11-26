import asyncio
import time
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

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
    ) -> None:
        self.loader = loader or DataLoader()
        self.publisher = publisher
        self.max_retries = max_retries
        self.w_svd = w_svd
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

                    # Construcción del índice de contenido TF-IDF
                    content_index = await asyncio.to_thread(ContentIndex, movies)
                    self.content_index = content_index

                    # Precálculo de vecinos más similares por película (top-K)
                    neighbors_index = await asyncio.to_thread(NeighborsIndex, content_index)
                    self.neighbors_index = neighbors_index

                    # Precálculo del índice de popularidad bayesiana (cold start)
                    popularity_index = await asyncio.to_thread(PopularityIndex, movies)
                    self.popularity_index = popularity_index

                    # Precálculo condicional del modelo colaborativo PureSVD (Commit 6 / Commit 7)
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
            logger.error(
                f"Fallo crítico definitivo en construcción de recomendador tras "
                f"{self.max_retries} intentos: {last_error}. Transición a estado 'failed'."
            )
            return False
