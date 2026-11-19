import os
import re
from contextlib import asynccontextmanager
from typing import Any

from auth import load_service_tokens, require_caller
from bson import ObjectId
from bson.errors import InvalidId
from cursor import (
    build_id_query,
    build_movie_id_query,
    decode_cursor,
    encode_cursor,
    normalize_id,
)
from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from flix_common.contracts.data_reader import (
    MAX_BATCH_SIZE,
    ROUTE_COUNT_MOVIES,
    ROUTE_COUNT_REVIEWS,
    ROUTE_GENRES,
    ROUTE_MOVIE_BY_ID,
    ROUTE_MOVIES,
    ROUTE_MOVIES_BATCH,
    ROUTE_REVIEWS,
    ROUTE_REVIEWS_BATCH,
    ROUTE_REVIEWS_BY_MOVIE,
    ROUTE_REVIEWS_BY_USER,
    CursorPage,
    MovieDetail,
    MovieFilter,
    MoviesBatchParams,
    MovieSummary,
    OffsetPage,
    ReviewItem,
    ReviewsBatchParams,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret
from pydantic import ValidationError
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import OperationFailure, PyMongoError

logger = setup_logger("data-reader")

# Configuración MongoDB
MONGO_HOST = os.getenv("MONGO_HOST", "mongo")
MONGO_PORT = int(os.getenv("MONGO_PORT", "27017"))
MONGO_DB = os.getenv("MONGO_DB", "peliculas-proyectos")
MONGO_USER = os.getenv("MONGO_USER", "reader_user")

# Proyección de campos liviana por inclusión para el catálogo
MOVIE_SUMMARY_PROJECTION = {
    "_id": 1,
    "title": 1,
    "year": 1,
    "genres": 1,
    "poster": 1,
    "runtime": 1,
    "rated": 1,
    "num_mflix_comments": 1,
    "imdb.rating": 1,
}

# Cache en memoria para géneros
_genres_cache: list[str] | None = None

# Cliente global único de MongoDB
_mongo_client: MongoClient | None = None


def get_db() -> Database:
    global _mongo_client
    if _mongo_client is None:
        mongo_pass = load_secret("mongo_reader_password")
        uri = f"mongodb://{MONGO_USER}:{mongo_pass}@{MONGO_HOST}:{MONGO_PORT}/{MONGO_DB}?authSource={MONGO_DB}"
        _mongo_client = MongoClient(
            uri,
            serverSelectionTimeoutMS=3000,
            maxPoolSize=50,
        )
    return _mongo_client[MONGO_DB]


def check_mongo() -> dict[str, Any]:
    try:
        db = get_db()
        db.command("ping")

        # Verificar rol asignado
        conn_status = db.command("connectionStatus")
        roles = conn_status.get("authInfo", {}).get("authenticatedUserRoles", [])
        role_name = "read"
        for r in roles:
            if r.get("db") == MONGO_DB:
                role_name = r.get("role", "read")

        # Comprobación de solo lectura: verificar que lectura funciona y escritura falla
        db.movies.find_one()
        can_write = False
        try:
            db.movies.insert_one({"_test": True})
            can_write = True
        except OperationFailure:
            can_write = False

        if can_write:
            return {
                "status": "degraded",
                "role": "readWrite",
                "database": MONGO_DB,
                "error": "El usuario posee permisos de escritura indebidos",
            }

        return {
            "status": "connected",
            "role": role_name,
            "database": MONGO_DB,
        }
    except PyMongoError as e:
        logger.error(f"Error al conectar con MongoDB: {e}")
        return {
            "status": "disconnected",
            "error": str(e),
        }


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Carga de tokens y conexión a base en arranque
    load_service_tokens()
    try:
        get_db().command("ping")
        logger.info("Conexión con MongoDB inicializada exitosamente")
    except (PyMongoError, OSError) as e:
        logger.warning(f"Aviso en arranque: MongoDB aún no responde ping: {e}")
    yield
    # Cierre ordenado
    global _mongo_client
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None


app = FastAPI(
    title="Data-Reader Service",
    version="0.2.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Healthcheck público interno
# ---------------------------------------------------------------------------
@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    mongo_status = check_mongo()
    is_healthy = (
        mongo_status.get("status") == "connected"
        and mongo_status.get("role") == "read"
    )

    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service="data-reader",
        status=current_status,
        details={
            "mongo": mongo_status,
        },
    )


# ---------------------------------------------------------------------------
# Endpoints de Películas (Catálogo y Agente)
# ---------------------------------------------------------------------------
def _build_movies_query(filter_params: MovieFilter) -> dict[str, Any]:
    query: dict[str, Any] = {}
    if filter_params.genre:
        # Tolerante: array contiene genre o string contiene subcadena
        escaped_genre = re.escape(filter_params.genre)
        query["$or"] = [
            {"genres": filter_params.genre},
            {"genres": {"$regex": escaped_genre, "$options": "i"}},
        ]

    if filter_params.title_search:
        # Búsqueda por prefijo anclado sensible a mayúsculas o insensibilizado
        escaped_title = re.escape(filter_params.title_search)
        query["title"] = {"$regex": f"^{escaped_title}", "$options": "i"}

    year_conditions: dict[str, Any] = {}
    if filter_params.year_min is not None:
        year_conditions["$gte"] = filter_params.year_min
    if filter_params.year_max is not None:
        year_conditions["$lte"] = filter_params.year_max
    if year_conditions:
        query["year"] = year_conditions

    return query


def _format_movie_summary(doc: dict[str, Any]) -> MovieSummary | None:
    """Extrae y formatea campos para MovieSummary con proyección de imdb_rating."""
    normalize_id(doc)
    imdb_obj = doc.get("imdb")
    if isinstance(imdb_obj, dict):
        doc["imdb_rating"] = imdb_obj.get("rating")

    try:
        return MovieSummary.model_validate(doc)
    except ValidationError as e:
        logger.warning(f"Omitiendo película {doc.get('id')} por fallo de validación: {e}")
        return None


@app.get(ROUTE_MOVIES)
def get_movies(
    genre: str | None = None,
    title_search: str | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    after: str | None = None,
    limit: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_BATCH_SIZE),
    caller: str = Depends(require_caller("cleaning_agent", "catalog", "recommender")),
) -> CursorPage[MovieSummary] | OffsetPage[MovieSummary]:
    after_id = decode_cursor(after) if after else None
    db = get_db()
    movie_filter = MovieFilter(
        genre=genre,
        title_search=title_search,
        year_min=year_min,
        year_max=year_max,
    )
    query = _build_movies_query(movie_filter)

    # Si se solicita paginación tradicional por offset (vista catálogo)
    if page is not None or page_size is not None:
        p = page or 1
        ps = page_size or 50
        skip = (p - 1) * ps
        total = db.movies.count_documents(query)
        cursor = (
            db.movies.find(query, MOVIE_SUMMARY_PROJECTION)
            .sort("year", -1)
            .skip(skip)
            .limit(ps)
        )
        items: list[MovieSummary] = []
        for d in cursor:
            formatted = _format_movie_summary(d)
            if formatted is not None:
                items.append(formatted)

        return OffsetPage[MovieSummary](items=items, total=total, page=p, page_size=ps)

    # Modo Cursor (para cleaning_agent o recomenders)
    if after_id is not None:
        query["_id"] = {"$gt": after_id}

    # Leer limit + 1 para saber si hay siguiente página
    raw_docs = list(
        db.movies.find(query, MOVIE_SUMMARY_PROJECTION)
        .sort("_id", 1)
        .limit(limit + 1)
    )

    has_more = len(raw_docs) > limit
    results_docs = raw_docs[:limit]

    # next_cursor calculado con el último doc crudo leído
    next_cursor = encode_cursor(results_docs[-1]) if (has_more and results_docs) else None

    items = []
    for d in results_docs:
        formatted = _format_movie_summary(d)
        if formatted is not None:
            items.append(formatted)

    return CursorPage[MovieSummary](items=items, next_cursor=next_cursor)


@app.post(ROUTE_MOVIES_BATCH)
def get_movies_batch(
    params: MoviesBatchParams,
    caller: str = Depends(require_caller("cleaning_agent", "catalog", "recommender")),
) -> list[dict[str, Any]]:
    """Devuelve documentos crudos con id normalizado sin descartar registros para el agente."""
    db = get_db()
    # Construcción de query tolerante a ObjectId o string
    candidate_ids: list[Any] = []
    for mid in params.movie_ids:
        candidate_ids.append(mid)
        if ObjectId.is_valid(mid):
            try:
                candidate_ids.append(ObjectId(mid))
            except (InvalidId, TypeError) as e:
                logger.debug(f"ID inválido para ObjectId {mid}: {e}")

    cursor = db.movies.find({"_id": {"$in": candidate_ids}})
    docs: list[dict[str, Any]] = []
    for d in cursor:
        docs.append(normalize_id(d))
    return docs


@app.get(ROUTE_COUNT_MOVIES)
def count_movies(
    genre: str | None = None,
    title_search: str | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    caller: str = Depends(require_caller("cleaning_agent", "catalog", "recommender")),
) -> dict[str, int]:
    db = get_db()
    movie_filter = MovieFilter(
        genre=genre,
        title_search=title_search,
        year_min=year_min,
        year_max=year_max,
    )
    query = _build_movies_query(movie_filter)
    total = db.movies.count_documents(query)
    return {"count": total}


@app.get(ROUTE_MOVIE_BY_ID)
def get_movie_by_id(
    movie_id: str,
    caller: str = Depends(
        require_caller("cleaning_agent", "catalog", "recommender", "user_service")
    ),
) -> MovieDetail:
    db = get_db()
    query = build_id_query(movie_id)
    doc = db.movies.find_one(query)
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Película no encontrada con ID {movie_id}",
        )

    normalize_id(doc)
    imdb_obj = doc.get("imdb")
    if isinstance(imdb_obj, dict):
        doc["imdb_rating"] = imdb_obj.get("rating")

    return MovieDetail.model_validate(doc)


@app.get(ROUTE_GENRES)
def get_genres(
    caller: str = Depends(require_caller("cleaning_agent", "catalog")),
) -> list[str]:
    """Lista de géneros únicos ordenados alfabéticamente con caché en memoria."""
    global _genres_cache
    if _genres_cache is not None:
        return _genres_cache

    db = get_db()
    raw_genres = db.movies.distinct("genres")
    unique_genres: set[str] = set()

    for item in raw_genres:
        if isinstance(item, str):
            # Tolera géneros sucios delimitados por coma o barra
            parts = re.split(r"[,/|]", item)
            for p in parts:
                cleaned = p.strip()
                if cleaned:
                    unique_genres.add(cleaned)
        elif isinstance(item, list):
            for g in item:
                if isinstance(g, str) and g.strip():
                    unique_genres.add(g.strip())

    sorted_genres = sorted(unique_genres)
    _genres_cache = sorted_genres
    return sorted_genres


# ---------------------------------------------------------------------------
# Endpoints de Reseñas (Catálogo y Agente)
# ---------------------------------------------------------------------------
def _format_review_item(doc: dict[str, Any]) -> ReviewItem | None:
    normalize_id(doc)
    if "movie_id" in doc and isinstance(doc["movie_id"], ObjectId):
        doc["movie_id"] = str(doc["movie_id"])

    try:
        return ReviewItem.model_validate(doc)
    except ValidationError as e:
        logger.warning(f"Omitiendo reseña {doc.get('id')} por fallo de validación: {e}")
        return None


@app.get(ROUTE_REVIEWS)
def get_reviews(
    after: str | None = None,
    limit: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    rating_is_null: bool | None = None,
    movie_id: str | None = None,
    user_id: str | None = None,
    caller: str = Depends(require_caller("cleaning_agent", "catalog", "recommender")),
) -> CursorPage[ReviewItem]:
    after_id = decode_cursor(after) if after else None
    db = get_db()
    query: dict[str, Any] = {}

    if movie_id:
        query.update(build_movie_id_query(movie_id))
    if user_id:
        query["user_id"] = user_id
    if rating_is_null is True:
        query["$or"] = [{"rating": None}, {"rating": {"$exists": False}}]
    elif rating_is_null is False:
        query["rating"] = {"$ne": None, "$exists": True}

    if after_id is not None:
        query["_id"] = {"$gt": after_id}

    raw_docs = list(db.reviews.find(query).sort("_id", 1).limit(limit + 1))
    has_more = len(raw_docs) > limit
    results_docs = raw_docs[:limit]

    next_cursor = encode_cursor(results_docs[-1]) if (has_more and results_docs) else None

    items = []
    for d in results_docs:
        formatted = _format_review_item(d)
        if formatted is not None:
            items.append(formatted)

    return CursorPage[ReviewItem](items=items, next_cursor=next_cursor)


@app.post(ROUTE_REVIEWS_BATCH)
def get_reviews_batch(
    params: ReviewsBatchParams,
    caller: str = Depends(require_caller("cleaning_agent")),
) -> CursorPage[dict[str, Any]]:
    """Entrega reseñas crudas con id normalizado para el cleaning-agent."""
    db = get_db()
    query: dict[str, Any] = {}
    if params.movie_id:
        query.update(build_movie_id_query(params.movie_id))
    if params.rating_is_null is True:
        query["$or"] = [{"rating": None}, {"rating": {"$exists": False}}]
    elif params.rating_is_null is False:
        query["rating"] = {"$ne": None, "$exists": True}

    if params.after:
        after_id = decode_cursor(params.after)
        query["_id"] = {"$gt": after_id}

    limit = params.limit
    raw_docs = list(db.reviews.find(query).sort("_id", 1).limit(limit + 1))
    has_more = len(raw_docs) > limit
    results_docs = raw_docs[:limit]

    next_cursor = encode_cursor(results_docs[-1]) if (has_more and results_docs) else None

    # Normalizar IDs y devolver documentos crudos completos
    docs = [normalize_id(d) for d in results_docs]
    return CursorPage[dict[str, Any]](items=docs, next_cursor=next_cursor)


@app.get(ROUTE_COUNT_REVIEWS)
def count_reviews(
    movie_id: str | None = None,
    user_id: str | None = None,
    rating_is_null: bool | None = None,
    caller: str = Depends(require_caller("cleaning_agent", "catalog", "recommender")),
) -> dict[str, int]:
    db = get_db()
    query: dict[str, Any] = {}
    if movie_id:
        query.update(build_movie_id_query(movie_id))
    if user_id:
        query["user_id"] = user_id
    if rating_is_null is True:
        query["$or"] = [{"rating": None}, {"rating": {"$exists": False}}]
    elif rating_is_null is False:
        query["rating"] = {"$ne": None, "$exists": True}

    total = db.reviews.count_documents(query)
    return {"count": total}


@app.get(ROUTE_REVIEWS_BY_MOVIE)
def get_reviews_by_movie(
    movie_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    sort_by: str = "date",
    sort_dir: str = "desc",
    caller: str = Depends(require_caller("cleaning_agent", "catalog")),
) -> OffsetPage[ReviewItem]:
    db = get_db()
    query = build_movie_id_query(movie_id)
    sort_direction = -1 if sort_dir == "desc" else 1
    sort_field = "rating" if sort_by == "rating" else "date"

    total = db.reviews.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.reviews.find(query).sort(sort_field, sort_direction).skip(skip).limit(page_size)

    items: list[ReviewItem] = []
    for d in cursor:
        formatted = _format_review_item(d)
        if formatted is not None:
            items.append(formatted)

    return OffsetPage[ReviewItem](items=items, total=total, page=page, page_size=page_size)


@app.get(ROUTE_REVIEWS_BY_USER)
def get_reviews_by_user(
    user_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    caller: str = Depends(require_caller("cleaning_agent", "catalog", "user_service")),
) -> OffsetPage[ReviewItem]:
    db = get_db()
    query = {"user_id": user_id}
    total = db.reviews.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.reviews.find(query).sort("date", -1).skip(skip).limit(page_size)

    items: list[ReviewItem] = []
    for d in cursor:
        formatted = _format_review_item(d)
        if formatted is not None:
            items.append(formatted)

    return OffsetPage[ReviewItem](items=items, total=total, page=page, page_size=page_size)
