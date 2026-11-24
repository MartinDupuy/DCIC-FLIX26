"""Cliente HTTP asíncrono para interactuar con catalog-service desde llm-service."""

import os
from typing import Any, Literal

import httpx
from flix_common.contracts.data_reader import (
    ROUTE_CATALOG_CANDIDATES,
    CatalogCandidate,
)
from flix_common.logger import setup_logger

logger = setup_logger("catalog-client")

DEFAULT_CATALOG_SERVICE_URL = os.getenv("CATALOG_SERVICE_URL", "http://catalog-service:8000")


class CatalogClientError(Exception):
    """Excepción al comunicarse con catalog-service."""

    def __init__(self, message: str, status_code: int = 502, retryable: bool = True):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class CatalogClient:
    """Cliente para la recuperación de candidatos cinematográficos desde catalog-service."""

    def __init__(
        self,
        base_url: str = DEFAULT_CATALOG_SERVICE_URL,
        client: httpx.AsyncClient | None = None,
        timeout: float = 10.0,
    ):
        self.base_url = base_url.rstrip("/")
        self._external_client = client
        self.timeout = timeout

    async def _get_client(self) -> httpx.AsyncClient:
        if self._external_client is not None:
            return self._external_client
        return httpx.AsyncClient(timeout=self.timeout)

    async def get_candidates(
        self,
        genre: str | None = None,
        year_from: int | None = None,
        year_to: int | None = None,
        min_rating: float | None = None,
        sort_by: Literal["imdb_rating", "popularity"] = "imdb_rating",
        title_search: str | None = None,
        limit: int = 30,
    ) -> list[CatalogCandidate]:
        """Consulta candidatos acotados en catalog-service (E6b-P4)."""
        params: dict[str, Any] = {"limit": min(limit, 30), "sort_by": sort_by}
        if genre:
            params["genre"] = genre
        if year_from is not None:
            params["year_from"] = year_from
        if year_to is not None:
            params["year_to"] = year_to
        if min_rating is not None:
            params["min_rating"] = min_rating
        if title_search:
            params["title_search"] = title_search

        url = f"{self.base_url}{ROUTE_CATALOG_CANDIDATES}"
        client = await self._get_client()
        should_close = self._external_client is None

        try:
            resp = await client.get(url, params=params)
            if resp.status_code == 200:
                raw_items = resp.json()
                if not isinstance(raw_items, list):
                    return []
                candidates: list[CatalogCandidate] = []
                for item in raw_items:
                    try:
                        candidates.append(CatalogCandidate.model_validate(item))
                    except Exception as e:
                        logger.warning(f"Error parseando candidato: {e}")
                return candidates

            raise CatalogClientError(
                f"catalog-service respondió {resp.status_code}: {resp.text}",
                status_code=502 if resp.status_code >= 500 else resp.status_code,
                retryable=resp.status_code in (502, 503, 504),
            )
        except httpx.TimeoutException as te:
            raise CatalogClientError(
                f"Timeout al conectar con catalog-service ({url}): {te}",
                status_code=504,
                retryable=True,
            ) from te
        except httpx.NetworkError as ne:
            raise CatalogClientError(
                f"Fallo de red al conectar con catalog-service ({url}): {ne}",
                status_code=503,
                retryable=True,
            ) from ne
        finally:
            if should_close:
                await client.aclose()
