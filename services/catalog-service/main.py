import asyncio
import json
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal
from urllib.error import URLError
from urllib.request import Request, urlopen

from audit_sanitizer import sanitize_audit_entry
from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from flix_common.client import DataReaderClient, DataReaderClientError
from flix_common.contracts.audit import AuditSummaryResponse
from flix_common.contracts.data_reader import (
    ROUTE_AUDIT_DETAILS,
    ROUTE_CATALOG_CANDIDATES,
    CatalogCandidate,
    MediaType,
    MovieDetail,
    MovieSummary,
    OffsetPage,
    RawDate,
    RawRating,
)
from flix_common.contracts.state import SystemState
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret
from lifecycle_consumer import LifecycleConsumer
from pydantic import BaseModel, ConfigDict, Field
from recommender_probe import watch_recommender
from state_machine import CatalogStateMachine

SERVICE_NAME = "catalog-service"
SECRET_NAME = "catalog_token"
DATA_READER_URL = os.getenv("DATA_READER_URL", "http://data-reader:8000")
READER_TIMEOUT = 3.0

logger = setup_logger(SERVICE_NAME)

state_machine = CatalogStateMachine()
lifecycle_consumer = LifecycleConsumer(state_machine=state_machine)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # 1. Reconciliación en arranque (§4.B) consultando curation-state en data-reader
    client = get_reader_client()
    try:
        curation = client.get_curation_state()
        if curation:
            completed = (
                curation.get("completed", False)
                if isinstance(curation, dict)
                else getattr(curation, "completed", False)
            )
            phase = (
                curation.get("phase", "cleaning")
                if isinstance(curation, dict)
                else getattr(curation, "phase", "cleaning")
            )
            if completed:
                state_machine.reconcile_from_curation(True, phase)
                logger.info("Estado reconciliado desde data-reader: curación previa completada")
    except (DataReaderClientError, OSError, ValueError, KeyError, AttributeError) as e:
        logger.warning(
            f"No se pudo consultar curation-state en arranque ({e}); iniciando en cleaning"
        )

    # 2. Conectar y lanzar consumidor de RabbitMQ en background
    try:
        await lifecycle_consumer.connect()
        lifecycle_consumer.start()
        logger.info("Consumidor de ciclo de vida iniciado correctamente")
    except (OSError, RuntimeError) as e:
        logger.warning(f"No se pudo conectar inmediatamente a RabbitMQ: {e}")

    probe_task = asyncio.create_task(watch_recommender(state_machine))

    yield

    # 3. Shutdown ordenado
    probe_task.cancel()
    try:
        await probe_task
    except asyncio.CancelledError:
        pass
    await lifecycle_consumer.stop()


app = FastAPI(title="Catalog-Service", version="0.1.0", lifespan=lifespan)


class CatalogReviewItem(BaseModel):
    """Representación pública de una reseña en el catálogo sin datos sensibles (user_email)."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(description="Identificador único de la reseña")
    movie_id: str = Field(description="Identificador de la película asociada")
    user_id: str = Field(description="Identificador del usuario autor")
    user_name: str | None = None
    rating: RawRating = None
    comment: str | None = None
    date: RawDate = None


def get_reader_token() -> str | None:
    """Carga el token de autenticación para consultar data-reader."""
    try:
        return load_secret(SECRET_NAME)
    except (OSError, ValueError, KeyError) as e:
        logger.warning(f"No se pudo cargar el secreto {SECRET_NAME}: {e}")
        return None


def get_reader_client() -> DataReaderClient:
    """Provee una instancia configurada de DataReaderClient para inyección de dependencias."""
    token = get_reader_token()
    return DataReaderClient(
        base_url=DATA_READER_URL,
        token=token,
        timeout=READER_TIMEOUT,
    )


ReaderClientDep = Annotated[DataReaderClient, Depends(get_reader_client)]


def handle_reader_error(e: DataReaderClientError) -> None:
    """Mapea errores de data-reader a códigos HTTP semánticos."""
    logger.error(f"Error de comunicación con data-reader: {e}")
    if e.status_code == 404:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recurso no encontrado en data-reader",
        )

    err_str = str(e).lower()
    if "timed out" in err_str or "timeout" in err_str or e.status_code == 504:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Tiempo de espera agotado al consultar data-reader",
        )

    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail=f"Error al consultar data-reader: {e}",
    )


def check_reader() -> dict[str, Any]:
    """Verifica conectividad básica con data-reader sin bloquear en caso de corte."""
    url = f"{DATA_READER_URL.rstrip('/')}/health"
    try:
        req = Request(url=url, headers={"Accept": "application/json"}, method="GET")
        with urlopen(req, timeout=1.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {
                "status": "reachable",
                "reader_status": data.get("status"),
                "url": DATA_READER_URL,
            }
    except (URLError, TimeoutError, OSError, ValueError) as e:
        logger.warning(f"No se pudo contactar a data-reader ({url}): {e}")
        return {
            "status": "unreachable",
            "url": DATA_READER_URL,
            "error": str(e),
        }


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    token = get_reader_token()
    token_configured = bool(token)
    reader_status = check_reader()
    current_state = state_machine.get_state()

    is_healthy = token_configured
    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    rabbit_connected = bool(
        lifecycle_consumer.connection and not lifecycle_consumer.connection.is_closed
    )

    return create_health_response(
        service=SERVICE_NAME,
        status=current_status,
        details={
            "token_configured": token_configured,
            "data_reader": reader_status,
            "system_phase": current_state.phase,
            "rabbitmq_connected": rabbit_connected,
        },
    )


@app.get("/status", response_model=SystemState)
def get_system_status() -> SystemState:
    """Retorna el estado vivo del sistema en memoria (§4.A, §7.6)."""
    return state_machine.get_state()


@app.get("/movies", response_model=OffsetPage[MovieSummary])
def list_movies(
    client: ReaderClientDep,
    genre: str | None = Query(default=None, description="Filtrar por género"),
    title_search: str | None = Query(
        default=None,
        max_length=100,
        description="Búsqueda por texto en título",
    ),
    media_type: MediaType | None = Query(
        default=None,
        description="Filtrar por tipo de contenido (movie o series)",
    ),
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(
        default=24,
        ge=1,
        le=48,
        description="Cantidad de películas por página (máx. 48)",
    ),
) -> OffsetPage[MovieSummary]:
    try:
        return client.list_movies(
            genre=genre,
            title_search=title_search,
            media_type=media_type,
            page=page,
            page_size=page_size,
        )
    except DataReaderClientError as e:
        handle_reader_error(e)


def normalize_title_query(title: str | None) -> str | None:
    """Normaliza la consulta de título para búsqueda por prefijo (E3a/E6b)."""
    if not title:
        return None
    cleaned = title.strip().strip("\"'").strip()
    cleaned = " ".join(cleaned.split())
    return cleaned if cleaned else None


def format_candidate(m: MovieSummary) -> CatalogCandidate:
    """Mapea un MovieSummary a CatalogCandidate asegurando tipos limpios (E6b-P4/P5)."""
    y: int | None = None
    if isinstance(m.year, int) and m.year > 0:
        y = m.year
    elif isinstance(m.year, str):
        match = re.search(r"\b(18|19|20)\d{2}\b", m.year)
        if match:
            y = int(match.group(0))

    genres_list: list[str] = []
    if isinstance(m.genres, list):
        genres_list = [str(g).strip() for g in m.genres if g]
    elif isinstance(m.genres, str):
        genres_list = [g.strip() for g in m.genres.split(",") if g.strip()]

    r: float | None = None
    if m.imdb_rating is not None:
        try:
            val = float(m.imdb_rating)
            if 0.0 <= val <= 10.0:
                r = round(val, 1)
        except (ValueError, TypeError):
            r = None

    overview_text: str | None = None
    if m.plot:
        clean_plot = str(m.plot).strip()
        overview_text = clean_plot[:300] if len(clean_plot) > 300 else clean_plot

    return CatalogCandidate(
        id=str(m.id),
        title=str(m.title or "Sin título"),
        year=y,
        genres=genres_list,
        imdb_rating=r,
        overview=overview_text,
        poster=m.poster,
    )


@app.get(ROUTE_CATALOG_CANDIDATES, response_model=list[CatalogCandidate])
def get_candidates(
    client: ReaderClientDep,
    genre: str | None = Query(default=None, description="Filtrar por género"),
    year_from: int | None = Query(
        default=None, ge=1880, le=2100, description="Año mínimo de estreno"
    ),
    year_to: int | None = Query(
        default=None, ge=1880, le=2100, description="Año máximo de estreno"
    ),
    min_rating: float | None = Query(
        default=None, ge=0.0, le=10.0, description="Calificación mínima IMDb"
    ),
    sort_by: Literal["imdb_rating", "popularity"] = Query(
        default="imdb_rating", description="Criterio de ordenamiento"
    ),
    title_search: str | None = Query(
        default=None, max_length=100, description="Búsqueda por título"
    ),
    limit: int = Query(default=30, ge=1, le=30, description="Máximo de candidatos (máx. 30)"),
) -> list[CatalogCandidate]:
    """Recupera candidatos acotados del catálogo para el asistente conversacional (E6b-P4)."""
    normalized_title = normalize_title_query(title_search)
    try:
        page_data = client.list_movies(
            genre=genre,
            title_search=normalized_title,
            year_min=year_from,
            year_max=year_to,
            min_rating=min_rating,
            sort_by=sort_by,
            page=1,
            page_size=limit,
        )
    except DataReaderClientError as e:
        handle_reader_error(e)

    candidates = [format_candidate(m) for m in page_data.items]
    return candidates[:limit]


@app.get("/movies/{movie_id}", response_model=MovieDetail)
def get_movie_detail(
    movie_id: str,
    client: ReaderClientDep,
) -> MovieDetail:
    try:
        data = client.get_movie_by_id(movie_id)
    except DataReaderClientError as e:
        handle_reader_error(e)

    if not data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Película {movie_id} no encontrada",
        )
    return MovieDetail.model_validate(data)


@app.get("/movies/{movie_id}/reviews", response_model=OffsetPage[CatalogReviewItem])
def get_movie_reviews(
    movie_id: str,
    client: ReaderClientDep,
    page: int = Query(default=1, ge=1, description="Número de página"),
    page_size: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Cantidad de reseñas por página (máx. 50)",
    ),
    sort_by: Literal["date", "rating"] = Query(
        default="date",
        description="Campo de ordenamiento",
    ),
    sort_dir: Literal["asc", "desc"] = Query(
        default="desc",
        description="Dirección de ordenamiento",
    ),
) -> OffsetPage[CatalogReviewItem]:
    try:
        movie = client.get_movie_by_id(movie_id)
    except DataReaderClientError as e:
        handle_reader_error(e)

    if not movie:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Película {movie_id} no encontrada",
        )

    try:
        page_data = client.list_reviews_by_movie(
            movie_id=movie_id,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )
    except DataReaderClientError as e:
        handle_reader_error(e)

    items = [
        CatalogReviewItem(
            id=r.id,
            movie_id=r.movie_id,
            user_id=r.user_id,
            user_name=r.user_name,
            rating=r.rating,
            comment=r.comment,
            date=r.date,
        )
        for r in page_data.items
    ]

    return OffsetPage[CatalogReviewItem](
        items=items,
        total=page_data.total,
        page=page_data.page,
        page_size=page_data.page_size,
    )


@app.get("/genres", response_model=list[str])
def get_genres(
    client: ReaderClientDep,
) -> list[str]:
    try:
        return client.get_genres()
    except DataReaderClientError as e:
        handle_reader_error(e)


@app.get("/audit/summary", response_model=AuditSummaryResponse)
def get_audit_summary(
    client: ReaderClientDep,
) -> AuditSummaryResponse:
    """Retorna el resumen consolidado de métricas macro de auditoría (§5.3)."""
    try:
        data = client.get_audit_summary()
        return AuditSummaryResponse.model_validate(data)
    except DataReaderClientError as e:
        handle_reader_error(e)


@app.get("/audit/details")
def get_audit_details(
    client: ReaderClientDep,
    anomaly_type: str | None = Query(default=None, description="Filtrar por tipo de anomalía"),
    entity_type: str | None = Query(default=None, description="Filtrar por entidad (movie/review)"),
    after: str | None = Query(default=None, description="Cursor opaco para paginación"),
    limit: int = Query(default=50, ge=1, le=100, description="Cantidad de registros"),
) -> dict[str, Any]:
    """Retorna registros de auditoría paginados con sanitización estricta de PII (§5.3)."""
    try:
        query_params: dict[str, Any] = {"limit": limit}
        if anomaly_type:
            query_params["anomaly_type"] = anomaly_type
        if entity_type:
            query_params["entity_type"] = entity_type
        if after:
            query_params["after"] = after

        resp = client._request("GET", ROUTE_AUDIT_DETAILS, query_params=query_params)
        raw_items = resp.get("items", []) if isinstance(resp, dict) else []
        sanitized_items = [sanitize_audit_entry(it) for it in raw_items]

        return {
            "items": sanitized_items,
            "next_cursor": resp.get("next_cursor") if isinstance(resp, dict) else None,
            "has_more": resp.get("has_more", False) if isinstance(resp, dict) else False,
            "total": resp.get("total") if isinstance(resp, dict) else None,
        }
    except DataReaderClientError as e:
        handle_reader_error(e)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": SERVICE_NAME, "status": "running"}
