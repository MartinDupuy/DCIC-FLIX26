import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flix_common.contracts.audit import (
    AuditBatchResult,
    AuditEntry,
    CurationState,
)
from flix_common.contracts.data_reader import (
    ROUTE_AUDIT_DETAILS,
    ROUTE_AUDIT_SUMMARY,
    ROUTE_COUNT_MOVIES,
    ROUTE_COUNT_REVIEWS,
    ROUTE_CURATION_STATE,
    ROUTE_GENRES,
    ROUTE_MOVIE_BY_ID,
    ROUTE_MOVIES,
    ROUTE_MOVIES_BATCH,
    ROUTE_REVIEWS,
    ROUTE_REVIEWS_BATCH,
    ROUTE_REVIEWS_BY_MOVIE,
    ROUTE_REVIEWS_BY_USER,
    ROUTE_USER_BY_ID,
    ROUTE_USERS,
    AuditDetailsParams,
    MediaType,
    MovieFilter,
    MoviesBatchParams,
    MovieSummary,
    OffsetPage,
    PaginationParams,
    ReviewItem,
    ReviewsBatchParams,
)
from flix_common.contracts.data_writer import (
    ROUTE_AUDIT_BATCH,
    ROUTE_DELETE_ENTITIES,
    ROUTE_MOVIES_BULK_UPDATE,
    ROUTE_REVIEWS_BULK_UPDATE,
    ROUTE_REVIEWS_UPDATE_BY_FILTER,
    BulkUpdateMoviesParams,
    BulkUpdateReviewsParams,
    BulkWriteResult,
    DeleteEntitiesParams,
    DeleteResult,
    RepointResult,
    RepointReviewsParams,
)
from flix_common.contracts.data_writer import (
    ROUTE_CURATION_STATE as ROUTE_WRITER_CURATION_STATE,
)


class DataReaderClientError(Exception):
    """Excepción base para errores de comunicación con data-reader."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class DataReaderClient:
    """Cliente HTTP tipado para el servicio data-reader."""

    def __init__(
        self,
        base_url: str = "http://data-reader:8000",
        token: str | None = None,
        timeout: float = 10.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        query_params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if query_params:
            clean_params = {k: v for k, v in query_params.items() if v is not None}
            if clean_params:
                url = f"{url}?{urlencode(clean_params)}"

        data = None
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        if json_body is not None:
            data = json.dumps(json_body, default=str).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = Request(url=url, data=data, headers=headers, method=method)

        try:
            with urlopen(req, timeout=self.timeout) as resp:
                resp_data = resp.read().decode("utf-8")
                if not resp_data:
                    return None
                return json.loads(resp_data)
        except HTTPError as e:
            if e.code == 404:
                return None
            body = e.read().decode("utf-8", errors="replace")
            raise DataReaderClientError(
                f"Error HTTP {e.code} desde data-reader: {body}",
                status_code=e.code,
            ) from e
        except URLError as e:
            raise DataReaderClientError(
                f"Fallo de conexión hacia data-reader ({url}): {e.reason}"
            ) from e

    def get_movies(
        self,
        filter_params: MovieFilter | None = None,
        pagination: PaginationParams | None = None,
    ) -> list[dict[str, Any]]:
        # TODO: Deprecar en E7 al unificar cleaning-agent con list_movies.
        params: dict[str, Any] = {}
        if filter_params:
            params.update(filter_params.model_dump(exclude_none=True))
        if pagination:
            params.update(pagination.model_dump(exclude_none=True))
        res = self._request("GET", ROUTE_MOVIES, query_params=params) or []
        if isinstance(res, dict):
            return res.get("items", [])
        return res if isinstance(res, list) else []

    def list_movies(
        self,
        genre: str | None = None,
        title_search: str | None = None,
        year_min: int | None = None,
        year_max: int | None = None,
        min_rating: float | None = None,
        sort_by: str | None = None,
        page: int = 1,
        page_size: int = 24,
        media_type: MediaType | str | None = None,
    ) -> OffsetPage[MovieSummary]:
        """Consulta el catálogo de películas paginado por offset con total."""
        params: dict[str, Any] = {
            "page": page,
            "page_size": page_size,
        }
        if genre:
            params["genre"] = genre
        if title_search:
            params["title_search"] = title_search
        if year_min is not None:
            params["year_min"] = year_min
        if year_max is not None:
            params["year_max"] = year_max
        if min_rating is not None:
            params["min_rating"] = min_rating
        if sort_by is not None:
            params["sort_by"] = sort_by
        if media_type is not None:
            params["media_type"] = media_type

        res = self._request("GET", ROUTE_MOVIES, query_params=params) or {}
        return OffsetPage[MovieSummary].model_validate(res)

    def list_reviews_by_movie(
        self,
        movie_id: str,
        page: int = 1,
        page_size: int = 10,
        sort_by: str = "date",
        sort_dir: str = "desc",
    ) -> OffsetPage[ReviewItem]:
        """Consulta reseñas de una película paginadas por offset con total."""
        path = ROUTE_REVIEWS_BY_MOVIE.format(movie_id=movie_id)
        params = {
            "page": page,
            "page_size": page_size,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
        }
        res = self._request("GET", path, query_params=params) or {}
        return OffsetPage[ReviewItem].model_validate(res)

    def get_movie_by_id(self, movie_id: str) -> dict[str, Any] | None:
        path = ROUTE_MOVIE_BY_ID.format(movie_id=movie_id)
        return self._request("GET", path)

    def get_movies_batch(self, movie_ids: list[str]) -> list[dict[str, Any]]:
        payload = MoviesBatchParams(movie_ids=movie_ids).model_dump()
        return self._request("POST", ROUTE_MOVIES_BATCH, json_body=payload) or []

    def count_movies(self) -> int:
        res = self._request("GET", ROUTE_COUNT_MOVIES)
        if isinstance(res, int):
            return res
        if isinstance(res, dict):
            return res.get("count", 0)
        return 0

    def get_genres(self) -> list[str]:
        return self._request("GET", ROUTE_GENRES) or []

    def get_reviews(
        self,
        pagination: PaginationParams | None = None,
    ) -> list[dict[str, Any]]:
        params = pagination.model_dump(exclude_none=True) if pagination else {}
        res = self._request("GET", ROUTE_REVIEWS, query_params=params) or []
        if isinstance(res, dict):
            return res.get("items", [])
        return res if isinstance(res, list) else []

    def get_reviews_by_movie(
        self,
        movie_id: str,
        pagination: PaginationParams | None = None,
    ) -> dict[str, Any]:
        path = ROUTE_REVIEWS_BY_MOVIE.format(movie_id=movie_id)
        params = pagination.model_dump(exclude_none=True) if pagination else {}
        return self._request("GET", path, query_params=params) or {}

    def get_reviews_by_user(
        self,
        user_id: str,
        pagination: PaginationParams | None = None,
    ) -> dict[str, Any]:
        path = ROUTE_REVIEWS_BY_USER.format(user_id=user_id)
        params = pagination.model_dump(exclude_none=True) if pagination else {}
        return self._request("GET", path, query_params=params) or {}

    def get_reviews_batch(
        self,
        params: ReviewsBatchParams,
    ) -> dict[str, Any]:
        return (
            self._request(
                "POST",
                ROUTE_REVIEWS_BATCH,
                json_body=params.model_dump(),
            )
            or {}
        )

    def count_reviews(self) -> int:
        res = self._request("GET", ROUTE_COUNT_REVIEWS)
        if isinstance(res, int):
            return res
        if isinstance(res, dict):
            return res.get("count", 0)
        return 0

    def get_users(
        self,
        q: str | None = None,
        pagination: PaginationParams | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if q:
            params["q"] = q
        if pagination:
            params.update(pagination.model_dump(exclude_none=True))
        return self._request("GET", ROUTE_USERS, query_params=params) or {}

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        path = ROUTE_USER_BY_ID.format(user_id=user_id)
        return self._request("GET", path)

    def get_curation_state(self) -> dict[str, Any] | None:
        return self._request("GET", ROUTE_CURATION_STATE)

    def get_audit_summary(self) -> dict[str, Any]:
        return self._request("GET", ROUTE_AUDIT_SUMMARY) or {}

    def get_audit_details(
        self,
        params: AuditDetailsParams | None = None,
        query_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        q_params: dict[str, Any] = {}
        if params:
            q_params.update(params.model_dump(exclude_none=True))
        if query_params:
            q_params.update(query_params)
        return (
            self._request(
                "GET",
                ROUTE_AUDIT_DETAILS,
                query_params=q_params,
            )
            or {}
        )

    def check_health(self) -> dict[str, Any]:
        return self._request("GET", "/health") or {}


class DataWriterClientError(Exception):
    """Excepción base para errores de comunicación con data-writer."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class DataWriterClient:
    """Cliente HTTP tipado para data-writer con autenticación Bearer estricta."""

    def __init__(
        self,
        base_url: str = "http://data-writer:8000",
        token: str | None = None,
        timeout: float = 15.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        query_params: dict[str, Any] | None = None,
        json_body: Any = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if query_params:
            clean_params = {k: v for k, v in query_params.items() if v is not None}
            if clean_params:
                url = f"{url}?{urlencode(clean_params)}"

        data = None
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        if json_body is not None:
            data = json.dumps(json_body, default=str).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = Request(url=url, data=data, headers=headers, method=method)

        try:
            with urlopen(req, timeout=self.timeout) as resp:
                resp_data = resp.read().decode("utf-8")
                if not resp_data:
                    return None
                return json.loads(resp_data)
        except HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            raise DataWriterClientError(
                f"Error HTTP {e.code} desde data-writer: {body}",
                status_code=e.code,
            ) from e
        except URLError as e:
            raise DataWriterClientError(
                f"Fallo de conexión hacia data-writer ({url}): {e.reason}"
            ) from e

    def bulk_update_movies(
        self,
        params: BulkUpdateMoviesParams | dict[str, Any],
    ) -> BulkWriteResult:
        payload = params.model_dump() if isinstance(params, BulkUpdateMoviesParams) else params
        data = self._request("POST", ROUTE_MOVIES_BULK_UPDATE, json_body=payload)
        return BulkWriteResult.model_validate(data)

    def bulk_update_reviews(
        self,
        params: BulkUpdateReviewsParams | dict[str, Any],
    ) -> BulkWriteResult:
        payload = params.model_dump() if isinstance(params, BulkUpdateReviewsParams) else params
        data = self._request("POST", ROUTE_REVIEWS_BULK_UPDATE, json_body=payload)
        return BulkWriteResult.model_validate(data)

    def repoint_reviews(
        self,
        params: RepointReviewsParams | dict[str, Any],
    ) -> RepointResult:
        payload = params.model_dump() if isinstance(params, RepointReviewsParams) else params
        data = self._request("POST", ROUTE_REVIEWS_UPDATE_BY_FILTER, json_body=payload)
        return RepointResult.model_validate(data)

    def delete_entities(
        self,
        params: DeleteEntitiesParams | dict[str, Any],
    ) -> DeleteResult:
        payload = params.model_dump() if isinstance(params, DeleteEntitiesParams) else params
        data = self._request("POST", ROUTE_DELETE_ENTITIES, json_body=payload)
        return DeleteResult.model_validate(data)

    def update_curation_state(
        self,
        state: CurationState | dict[str, Any],
    ) -> dict[str, Any]:
        payload = state.model_dump() if isinstance(state, CurationState) else state
        return self._request("POST", ROUTE_WRITER_CURATION_STATE, json_body=payload) or {}

    def save_audit_batch(
        self,
        entries: list[AuditEntry] | list[dict[str, Any]],
    ) -> AuditBatchResult:
        payload = [e.model_dump(mode="json") if isinstance(e, AuditEntry) else e for e in entries]
        data = self._request("POST", ROUTE_AUDIT_BATCH, json_body=payload)
        return AuditBatchResult.model_validate(data)

    def check_health(self) -> dict[str, Any]:
        return self._request("GET", "/health") or {}
