import asyncio
from datetime import datetime, timezone
from enum import StrEnum

from content_index import ContentIndex
from domain import Movie, Review
from flix_common.logger import setup_logger
from loader import DataLoader
from neighbors import NeighborsIndex
from popularity import PopularityIndex
from user_recommender import UserRecommenderIndex

logger = setup_logger("recommender-service.state")


class RecommenderStatus(StrEnum):
    WAITING = "waiting"
    BUILDING = "building"
    READY = "ready"
    FAILED = "failed"


class RecommenderState:
    """Coordinador del ciclo de vida y almacenamiento en memoria del recomendador."""

    def __init__(self, loader: DataLoader | None = None) -> None:
        self.loader = loader or DataLoader()
        self.status = RecommenderStatus.WAITING
        self.movies: list[Movie] = []
        self.reviews: list[Review] = []
        self.movies_count: int = 0
        self.reviews_count: int = 0
        self.content_index: ContentIndex | None = None
        self.neighbors_index: NeighborsIndex | None = None
        self.popularity_index: PopularityIndex | None = None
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
            # Si ya se encuentra en construcción activa
            if self.status == RecommenderStatus.BUILDING:
                return False

            prev_status = self.status
            self.status = RecommenderStatus.BUILDING
            logger.info(
                f"Transición a estado 'building'. Disparado por: '{trigger_source}'."
            )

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

                # Precálculo de recomendaciones personalizadas por usuario con explicaciones
                user_recommender_index = await asyncio.to_thread(
                    UserRecommenderIndex,
                    content_index,
                    popularity_index,
                    reviews,
                )
                self.user_recommender_index = user_recommender_index
                self.status = RecommenderStatus.READY
                logger.info(
                    "Índices de recomendación construidos exitosamente. Estado: 'ready'."
                )
                return True
            except Exception as e:
                logger.error(f"Error crítico durante la carga de datos: {e}")
                self.status = prev_status
                raise
