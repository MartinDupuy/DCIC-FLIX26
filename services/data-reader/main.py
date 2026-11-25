import os
import re
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from auth import (
    SCOPE_AUDIT,
    SCOPE_AUDIT_DETAILS,
    SCOPE_CURATION_STATE,
    SCOPE_GENRES,
    SCOPE_MOVIE_DETAIL,
    SCOPE_MOVIES_BATCH,
    SCOPE_MOVIES_READ,
    SCOPE_REVIEWS_BATCH,
    SCOPE_REVIEWS_READ,
    SCOPE_USERS,
    load_service_tokens,
    require_caller,
)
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
from flix_common.contracts.audit import (
    DEFAULT_CURATION_STATE,
    AnomalyType,
    AuditMetricGroup,
    AuditSummaryResponse,
    CurationState,
)
from flix_common.contracts.data_reader import (
    MAX_BATCH_SIZE,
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
    CursorPage,
    MediaType,
    MovieDetail,
    MovieFilter,
    MoviesBatchParams,
    MovieSummary,
    OffsetPage,
    ReviewItem,
    ReviewsBatchParams,
    UserSummary,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.secrets import load_secret
from pydantic import ValidationError
from pymongo import MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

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
    "imdb.votes": 1,
    "directors": 1,
    "cast": 1,
    "plot": 1,
}

# Cache en memoria para géneros (TTL de 60s con doble chequeo y reloj inyectable)
_genres_cache: list[str] | None = None
_genres_cache_time: float = 0.0
_genres_lock = threading.Lock()
GENRES_CACHE_TTL = 60.0  # segundos

# Cache en memoria para usuarios (TTL de 60s con doble chequeo y reloj inyectable)
_users_cache: list[UserSummary] | None = None
_users_cache_time: float = 0.0
_users_lock = threading.Lock()
USERS_CACHE_TTL = 60.0  # segundos

# Cache en memoria para audit_summary (TTL de 5s con doble chequeo y reloj inyectable)
_audit_summary_cache: AuditSummaryResponse | None = None
_audit_summary_cache_time: float = 0.0
_audit_lock = threading.Lock()
AUDIT_CACHE_TTL = 5.0  # segundos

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

        # Comprobación de lectura
        db.movies.find_one()

        if role_name != "read":
            return {
                "status": "degraded",
                "role": role_name,
                "database": MONGO_DB,
                "error": "El usuario no posee permisos exclusivos de solo lectura",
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


def get_cached_users(
    db: Database,
    time_fn: Callable[[], float] = time.time,
) -> list[UserSummary]:
    """Obtiene usuarios desde MongoDB con caché en memoria (TTL 60s) y doble chequeo."""
    global _users_cache, _users_cache_time
    now = time_fn()
    if _users_cache is None or (now - _users_cache_time) > USERS_CACHE_TTL:
        with _users_lock:
            # Doble chequeo dentro del lock
            if _users_cache is None or (now - _users_cache_time) > USERS_CACHE_TTL:
                pipeline = [
                    {"$match": {"user_id": {"$nin": [None, ""], "$exists": True}}},
                    {
                        "$group": {
                            "_id": "$user_id",
                            "user_name": {"$min": "$user_name"},
                            "user_email": {"$min": "$user_email"},
                            "reviews_count": {"$sum": 1},
                        }
                    },
                    {"$sort": {"_id": 1}},
                ]
                cursor = db.reviews.aggregate(pipeline, maxTimeMS=5000)
                users = []
                for doc in cursor:
                    users.append(
                        UserSummary(
                            user_id=str(doc["_id"]),
                            user_name=doc.get("user_name"),
                            user_email=doc.get("user_email"),
                            reviews_count=doc.get("reviews_count", 0),
                        )
                    )
                _users_cache = users
                _users_cache_time = now
    return _users_cache


def invalidate_users_cache() -> None:
    """Invalida la caché de usuarios cuando cambia el estado de curación o datos."""
    global _users_cache, _users_cache_time
    with _users_lock:
        _users_cache = None
        _users_cache_time = 0.0


def get_cached_genres(
    db: Database,
    time_fn: Callable[[], float] = time.time,
) -> list[str]:
    """Obtiene géneros únicos ordenados alfabéticamente con caché (TTL 60s) y doble chequeo."""
    global _genres_cache, _genres_cache_time
    now = time_fn()
    if _genres_cache is None or (now - _genres_cache_time) > GENRES_CACHE_TTL:
        with _genres_lock:
            if _genres_cache is None or (now - _genres_cache_time) > GENRES_CACHE_TTL:
                raw_genres = db.movies.distinct("genres")
                unique_genres: set[str] = set()

                for item in raw_genres:
                    if isinstance(item, str):
                        parts = re.split(r"[,/|]", item)
                        for p in parts:
                            cleaned = p.strip()
                            if cleaned:
                                unique_genres.add(cleaned)
                    elif isinstance(item, list):
                        for g in item:
                            if isinstance(g, str) and g.strip():
                                unique_genres.add(g.strip())

                _genres_cache = sorted(unique_genres)
                _genres_cache_time = now
    return _genres_cache


def invalidate_genres_cache() -> None:
    """Invalida la caché de géneros cuando cambia el catálogo."""
    global _genres_cache, _genres_cache_time
    with _genres_lock:
        _genres_cache = None
        _genres_cache_time = 0.0


def get_cached_audit_summary(
    db: Database,
    time_fn: Callable[[], float] = time.time,
) -> AuditSummaryResponse:
    """Calcula resumen de auditoría mediante un camino único ($group sobre audit_log)."""
    global _audit_summary_cache, _audit_summary_cache_time
    now = time_fn()
    if _audit_summary_cache is None or (now - _audit_summary_cache_time) > AUDIT_CACHE_TTL:
        with _audit_lock:
            if _audit_summary_cache is None or (now - _audit_summary_cache_time) > AUDIT_CACHE_TTL:
                logger.info("Recalculando audit_summary mediante agregación cruzada...")
                # Conteo vivo sobre reviews para reseñas con rating ausente o nulo
                unimputed_count = db.reviews.count_documents({"rating": None})

                # Agregación cruzada única: anomaly_type x entity_type x imputation_method
                pipeline_breakdown = [
                    {
                        "$group": {
                            "_id": {
                                "anomaly_type": "$anomaly_type",
                                "entity_type": "$entity_type",
                                "imputation_method": "$imputation_method",
                            },
                            "count": {"$sum": 1},
                        }
                    }
                ]

                breakdown: list[AuditMetricGroup] = []
                by_type: dict[str, int] = {}
                by_entity: dict[str, int] = {}

                for d in db.audit_log.aggregate(pipeline_breakdown, maxTimeMS=5000):
                    group_id = d.get("_id") or {}
                    raw_type = group_id.get("anomaly_type")
                    raw_entity = group_id.get("entity_type")
                    raw_method = group_id.get("imputation_method")
                    count = int(d.get("count", 0))

                    if raw_type is not None and raw_entity is not None:
                        try:
                            valid_type = AnomalyType(raw_type)
                        except ValueError:
                            valid_type = raw_type  # type: ignore[assignment]

                        breakdown.append(
                            AuditMetricGroup(
                                anomaly_type=valid_type,
                                entity_type=raw_entity,
                                imputation_method=raw_method,
                                count=count,
                            )
                        )

                        str_type = str(raw_type)
                        str_entity = str(raw_entity)
                        by_type[str_type] = by_type.get(str_type, 0) + count
                        by_entity[str_entity] = by_entity.get(str_entity, 0) + count

                total = sum(by_type.values())
                _audit_summary_cache = AuditSummaryResponse(
                    total_anomalies=total,
                    by_type=by_type,
                    by_entity=by_entity,
                    unresolvable_reviews_count=unimputed_count,
                    breakdown=breakdown,
                )
                _audit_summary_cache_time = now
    return _audit_summary_cache


def invalidate_audit_cache() -> None:
    """Invalida la caché del resumen de auditoría."""
    global _audit_summary_cache, _audit_summary_cache_time
    with _audit_lock:
        _audit_summary_cache = None
        _audit_summary_cache_time = 0.0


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
    is_healthy = mongo_status.get("status") == "connected" and mongo_status.get("role") == "read"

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
    if filter_params.media_type:
        query["type"] = filter_params.media_type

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

    if filter_params.min_rating is not None:
        query["imdb.rating"] = {"$gte": filter_params.min_rating}

    return query


def _format_movie_summary(doc: dict[str, Any]) -> MovieSummary | None:
    """Extrae y formatea campos para MovieSummary con proyección de imdb_rating y imdb_votes."""
    normalize_id(doc)
    imdb_obj = doc.get("imdb")
    if isinstance(imdb_obj, dict):
        raw_r = imdb_obj.get("rating")
        try:
            has_rating = raw_r is not None and str(raw_r).strip()
            doc["imdb_rating"] = float(raw_r) if has_rating else None
        except (ValueError, TypeError):
            doc["imdb_rating"] = None

        raw_v = imdb_obj.get("votes")
        if isinstance(raw_v, str):
            raw_v = raw_v.replace(",", "").strip()
        try:
            has_votes = raw_v is not None and str(raw_v).strip()
            doc["imdb_votes"] = int(raw_v) if has_votes else None
        except (ValueError, TypeError):
            doc["imdb_votes"] = None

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
    min_rating: float | None = None,
    sort_by: str | None = None,
    media_type: MediaType | None = None,
    after: str | None = None,
    limit: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    page: int | None = Query(default=None, ge=1),
    page_size: int | None = Query(default=None, ge=1, le=MAX_BATCH_SIZE),
    caller: str = Depends(require_caller(*SCOPE_MOVIES_READ)),
) -> CursorPage[MovieSummary] | OffsetPage[MovieSummary]:
    after_id = decode_cursor(after) if after else None
    db = get_db()
    movie_filter = MovieFilter(
        genre=genre,
        title_search=title_search,
        year_min=year_min,
        year_max=year_max,
        min_rating=min_rating,
        sort_by=sort_by,
        media_type=media_type,
    )
    query = _build_movies_query(movie_filter)

    # Si se solicita paginación tradicional por offset (vista catálogo)
    if page is not None or page_size is not None:
        p = page or 1
        ps = page_size or 50
        skip = (p - 1) * ps
        total = db.movies.count_documents(query)

        sort_spec: list[tuple[str, int]]
        if sort_by in ("imdb_rating", "rating"):
            sort_spec = [("imdb.rating", -1), ("imdb.votes", -1), ("_id", 1)]
        elif sort_by in ("popularity", "votes"):
            sort_spec = [("imdb.votes", -1), ("imdb.rating", -1), ("_id", 1)]
        else:
            sort_spec = [("year", -1), ("_id", 1)]

        if not title_search and not sort_by:
            pipeline: list[dict[str, Any]] = [
                {"$match": query},
                {
                    "$addFields": {
                        "_has_poster": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$eq": [{"$type": "$poster"}, "string"]},
                                        {"$ne": ["$poster", ""]},
                                    ]
                                },
                                1,
                                0,
                            ]
                        }
                    }
                },
                {"$sort": {"_has_poster": -1, "year": -1, "_id": 1}},
                {"$skip": skip},
                {"$limit": ps},
                {"$project": MOVIE_SUMMARY_PROJECTION},
            ]
            cursor = db.movies.aggregate(pipeline)
        else:
            cursor = (
                db.movies.find(query, MOVIE_SUMMARY_PROJECTION)
                .sort(sort_spec)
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
    raw_docs = list(db.movies.find(query, MOVIE_SUMMARY_PROJECTION).sort("_id", 1).limit(limit + 1))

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
    caller: str = Depends(require_caller(*SCOPE_MOVIES_BATCH)),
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
    caller: str = Depends(require_caller(*SCOPE_MOVIES_READ)),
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
    caller: str = Depends(require_caller(*SCOPE_MOVIE_DETAIL)),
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
    caller: str = Depends(require_caller(*SCOPE_GENRES)),
) -> list[str]:
    """Lista de géneros únicos ordenados alfabéticamente con caché en memoria."""
    return get_cached_genres(get_db())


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
    caller: str = Depends(require_caller(*SCOPE_REVIEWS_READ)),
) -> CursorPage[ReviewItem]:
    after_id = decode_cursor(after) if after else None
    db = get_db()
    query: dict[str, Any] = {}

    if movie_id:
        query.update(build_movie_id_query(movie_id))
    if user_id:
        query["user_id"] = user_id
    if rating_is_null is True:
        query["rating"] = None
    elif rating_is_null is False:
        query["rating"] = {"$ne": None}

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
    caller: str = Depends(require_caller(*SCOPE_REVIEWS_BATCH)),
) -> CursorPage[dict[str, Any]]:
    """Entrega reseñas crudas con id normalizado para el cleaning-agent."""
    db = get_db()
    query: dict[str, Any] = {}
    if params.movie_id:
        query.update(build_movie_id_query(params.movie_id))
    if params.rating_is_null is True:
        query["rating"] = None
    elif params.rating_is_null is False:
        query["rating"] = {"$ne": None}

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
    caller: str = Depends(require_caller(*SCOPE_REVIEWS_READ)),
) -> dict[str, int]:
    db = get_db()
    query: dict[str, Any] = {}
    if movie_id:
        query.update(build_movie_id_query(movie_id))
    if user_id:
        query["user_id"] = user_id
    if rating_is_null is True:
        query["rating"] = None
    elif rating_is_null is False:
        query["rating"] = {"$ne": None}

    total = db.reviews.count_documents(query)
    return {"count": total}


@app.get(ROUTE_REVIEWS_BY_MOVIE)
def get_reviews_by_movie(
    movie_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    sort_by: str = "date",
    sort_dir: str = "desc",
    caller: str = Depends(require_caller(*SCOPE_MOVIE_DETAIL)),
) -> OffsetPage[ReviewItem]:
    db = get_db()
    query = build_movie_id_query(movie_id)
    sort_direction = -1 if sort_dir == "desc" else 1
    sort_field = "rating" if sort_by == "rating" else "date"

    total = db.reviews.count_documents(query)
    skip = (page - 1) * page_size
    cursor = (
        db.reviews.find(query)
        .sort([(sort_field, sort_direction), ("_id", 1)])
        .skip(skip)
        .limit(page_size)
    )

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
    caller: str = Depends(require_caller(*SCOPE_USERS)),
) -> OffsetPage[ReviewItem]:
    db = get_db()
    query = {"user_id": user_id}
    total = db.reviews.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.reviews.find(query).sort([("date", -1), ("_id", 1)]).skip(skip).limit(page_size)

    items: list[ReviewItem] = []
    for d in cursor:
        formatted = _format_review_item(d)
        if formatted is not None:
            items.append(formatted)

    return OffsetPage[ReviewItem](items=items, total=total, page=page, page_size=page_size)


# ---------------------------------------------------------------------------
# Endpoints de Usuarios (§7.3 Selector y Perfil de Usuario)
# ---------------------------------------------------------------------------
@app.get(ROUTE_USERS)
def get_users(
    q: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    caller: str = Depends(require_caller(*SCOPE_USERS)),
) -> OffsetPage[UserSummary]:
    """Lista usuarios agrupados determinísticamente con caché (60s) y filtro por prefijo/nombre."""
    db = get_db()
    users = get_cached_users(db)

    filtered = users
    if q:
        q_clean = q.strip().lower()
        # user_id por prefijo o user_name como subcadena insensible a mayúsculas
        filtered = [
            u
            for u in users
            if u.user_id.lower().startswith(q_clean)
            or (u.user_name and q_clean in u.user_name.lower())
        ]

    total = len(filtered)
    skip = (page - 1) * page_size
    items = filtered[skip : skip + page_size]
    return OffsetPage[UserSummary](items=items, total=total, page=page, page_size=page_size)


@app.get(ROUTE_USER_BY_ID)
def get_user_by_id(
    user_id: str,
    caller: str = Depends(require_caller(*SCOPE_USERS)),
) -> UserSummary:
    """Obtiene el resumen de un usuario específico; devuelve 404 si no existe."""
    db = get_db()
    users = get_cached_users(db)
    for u in users:
        if u.user_id == user_id:
            return u

    # Fallback si no estuviese en caché
    doc = db.reviews.find_one({"user_id": user_id})
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Usuario '{user_id}' no encontrado",
        )
    count = db.reviews.count_documents({"user_id": user_id})
    return UserSummary(
        user_id=user_id,
        user_name=doc.get("user_name"),
        user_email=doc.get("user_email"),
        reviews_count=count,
    )


# ---------------------------------------------------------------------------
# Endpoints de Estado de Curación y Auditoría (§4.B Warm Start y §5.3 Métricas)
# ---------------------------------------------------------------------------
@app.get(ROUTE_CURATION_STATE)
def get_curation_state(
    caller: str = Depends(require_caller(*SCOPE_CURATION_STATE)),
) -> CurationState:
    """Consulta curation_state. Devuelve default si no existe y 503 si Mongo no responde."""
    db = get_db()
    try:
        doc = db.curation_state.find_one({"_id": "curation"})
    except (PyMongoError, OSError) as e:
        logger.error(f"Error al conectar con MongoDB en curation-state: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Base de datos no disponible para consultar estado de curación",
        ) from e

    if doc is None:
        return DEFAULT_CURATION_STATE

    return CurationState.model_validate(doc)


@app.get(ROUTE_AUDIT_SUMMARY)
def get_audit_summary(
    caller: str = Depends(require_caller(*SCOPE_AUDIT)),
) -> AuditSummaryResponse:
    """Resumen agregado de auditoría ($group) con caché breve de 5 segundos."""
    db = get_db()
    return get_cached_audit_summary(db)


@app.get(ROUTE_AUDIT_DETAILS)
def get_audit_details(
    anomaly_type: str | None = None,
    entity_type: str | None = None,
    after: str | None = None,
    limit: int = Query(default=50, ge=1, le=MAX_BATCH_SIZE),
    caller: str = Depends(require_caller(*SCOPE_AUDIT_DETAILS)),
) -> CursorPage[dict[str, Any]]:
    """Detalle de registros de auditoría saneados paginado por cursor opaco."""
    after_id = decode_cursor(after) if after else None
    db = get_db()
    query: dict[str, Any] = {}
    if anomaly_type:
        query["anomaly_type"] = anomaly_type
    if entity_type:
        query["entity_type"] = entity_type

    if after_id is not None:
        query["_id"] = {"$gt": after_id}

    raw_docs = list(db.audit_log.find(query).sort("_id", 1).limit(limit + 1))
    has_more = len(raw_docs) > limit
    results_docs = raw_docs[:limit]

    next_cursor = encode_cursor(results_docs[-1]) if (has_more and results_docs) else None
    items = [normalize_id(d) for d in results_docs]
    return CursorPage[dict[str, Any]](items=items, next_cursor=next_cursor)
