import os
import time
from typing import Any

from domain import Movie, Review
from flix_common.client import DataReaderClient, DataReaderClientError
from flix_common.contracts.data_reader import PaginationParams
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret_optional

logger = setup_logger("recommender-service.loader")

DATA_READER_URL = os.getenv("DATA_READER_URL", "http://data-reader:8000")


class DataLoader:
    """Cargador masivo y paginado de catálogo y valoraciones desde data-reader."""

    def __init__(
        self,
        client: Any = None,
        page_size: int = 500,
        max_retries: int = 3,
        retry_delay: float = 0.5,
    ) -> None:
        self.page_size = page_size
        self.max_retries = max_retries
        self.retry_delay = retry_delay

        if client is not None:
            self.client = client
        else:
            token = load_secret_optional("recommender_token") or os.getenv("DATA_READER_TOKEN")
            self.client = DataReaderClient(base_url=DATA_READER_URL, token=token, timeout=15.0)

    def _execute_with_retry(
        self,
        operation_name: str,
        func: Any,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                return func(*args, **kwargs)
            except (DataReaderClientError, OSError, ConnectionError) as e:
                last_error = e
                logger.warning(
                    f"Fallo en {operation_name} (intento {attempt}/{self.max_retries}): {e}"
                )
                if attempt < self.max_retries:
                    time.sleep(self.retry_delay * attempt)
        raise RuntimeError(
            f"Fallo persistente tras {self.max_retries} intentos en {operation_name}: {last_error}"
        ) from last_error

    def load_movies(self) -> list[Movie]:
        """Carga todas las películas paginando por offset de manera transparente."""
        movies: list[Movie] = []
        page = 1
        while True:
            pagination = PaginationParams(page=page, page_size=self.page_size)
            resp = self._execute_with_retry(
                f"load_movies(page={page})",
                self.client.get_movies,
                pagination=pagination,
            )

            batch: list[dict[str, Any]] = []
            total_pages = 0
            if isinstance(resp, dict):
                batch = resp.get("items", [])
                total_pages = int(resp.get("total_pages") or 0)
            elif isinstance(resp, list):
                batch = resp

            if not batch:
                break

            for item in batch:
                if isinstance(item, dict):
                    movies.append(Movie.from_dict(item))

            if total_pages > 0 and page >= total_pages:
                break
            if total_pages == 0 and len(batch) < self.page_size:
                break
            page += 1

        logger.info(f"Cargadas {len(movies)} películas desde data-reader.")
        return movies

    def load_imputed_review_ids(self) -> set[str]:
        """Recupera los IDs de todas las reseñas con rating imputado desde la auditoría.

        Falla explícitamente si la auditoría no está accesible, evitando suponer
        erróneamente que todos los ratings son originales (§5 N1).
        """
        imputed_ids: set[str] = set()
        cursor: str | None = None
        while True:
            query_params: dict[str, Any] = {
                "anomaly_type": "imputed_rating",
                "entity_type": "review",
                "limit": self.page_size,
            }
            if cursor:
                query_params["after"] = cursor

            resp = self._execute_with_retry(
                f"load_imputed_review_ids(cursor={cursor})",
                self.client.get_audit_details,
                query_params=query_params,
            )

            batch: list[dict[str, Any]] = []
            next_cursor: str | None = None
            if isinstance(resp, dict):
                batch = resp.get("items", [])
                next_cursor = resp.get("next_cursor")
            elif isinstance(resp, list):
                batch = resp

            for item in batch:
                if isinstance(item, dict):
                    entity_id = item.get("entity_id")
                    if entity_id:
                        imputed_ids.add(str(entity_id).strip())

            if not next_cursor or not batch:
                break
            cursor = next_cursor

        logger.info(
            f"Recuperados {len(imputed_ids)} IDs de reseñas con rating imputado desde auditoría."
        )
        return imputed_ids

    def load_reviews(
        self,
        imputed_review_ids: set[str] | None = None,
    ) -> list[Review]:
        """Carga todas las reseñas mediante cursor paginado de data-reader.

        Discrimina procedencia (original vs imputado) según el conjunto de IDs
        proveniente de la auditoría (§5 N1).
        """
        reviews: list[Review] = []
        cursor: str | None = None
        imputed_set = imputed_review_ids or set()
        count_imputed = 0

        while True:
            query_params: dict[str, Any] = {"limit": self.page_size}
            if cursor:
                query_params["after"] = cursor

            resp = self._execute_with_retry(
                f"load_reviews(cursor={cursor})",
                self.client._request,
                "GET",
                "/reviews",
                query_params=query_params,
            )

            batch: list[dict[str, Any]] = []
            next_cursor: str | None = None
            if isinstance(resp, dict):
                batch = resp.get("items", [])
                next_cursor = resp.get("next_cursor")
            elif isinstance(resp, list):
                batch = resp

            if not batch:
                break

            for item in batch:
                if isinstance(item, dict):
                    raw_id = str(item.get("id") or item.get("_id") or "").strip()
                    is_imputed = raw_id in imputed_set
                    if is_imputed:
                        count_imputed += 1
                    reviews.append(Review.from_dict(item, is_imputed=is_imputed))

            if not next_cursor:
                break
            cursor = next_cursor

        count_original = len(reviews) - count_imputed
        logger.info(
            f"Cargadas {len(reviews)} reseñas ({count_original} originales, "
            f"{count_imputed} imputadas) desde data-reader."
        )
        return reviews

    def load_all(self) -> tuple[list[Movie], list[Review]]:
        """Ejecuta la carga secuencial completa de procedencia, películas y reseñas."""
        start_t = time.perf_counter()
        imputed_ids = self.load_imputed_review_ids()
        movies = self.load_movies()
        reviews = self.load_reviews(imputed_review_ids=imputed_ids)
        duration = time.perf_counter() - start_t
        logger.info(
            f"Carga finalizada en {duration:.2f}s: {len(movies)} películas, "
            f"{len(reviews)} reseñas ({len(imputed_ids)} imputadas reconocidas)."
        )
        return movies, reviews
