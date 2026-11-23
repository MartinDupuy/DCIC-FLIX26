import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any

from auth import load_cleaning_agent_token, require_cleaning_agent
from bson import ObjectId
from bson.errors import InvalidId
from consumer import InteractionConsumer
from fastapi import Depends, FastAPI, HTTPException, Response, status
from flix_common.contracts.audit import (
    AuditBatchResult,
    AuditEntry,
    CurationState,
)
from flix_common.contracts.data_reader import MAX_BATCH_SIZE
from flix_common.contracts.data_writer import (
    ROUTE_AUDIT_BATCH,
    ROUTE_CURATION_STATE,
    ROUTE_DELETE_ENTITIES,
    ROUTE_MOVIES_BULK_UPDATE,
    ROUTE_REVIEWS_BULK_UPDATE,
    ROUTE_REVIEWS_UPDATE_BY_FILTER,
    BulkUpdateMoviesParams,
    BulkUpdateReviewsParams,
    DeleteEntitiesParams,
    DeleteResult,
    RepointResult,
    RepointReviewsParams,
)
from flix_common.contracts.data_writer import (
    BulkWriteResult as FlixBulkWriteResult,
)
from flix_common.health import HealthCheckResponse, HealthStatus, create_health_response
from flix_common.logger import setup_logger
from flix_common.rabbitmq import check_rabbitmq_health
from flix_common.secrets import load_secret
from pymongo import MongoClient, UpdateOne
from pymongo.database import Database
from pymongo.errors import BulkWriteError, DuplicateKeyError, PyMongoError

logger = setup_logger("data-writer")

# Configuración de entornos
MONGO_HOST = os.getenv("MONGO_HOST", "mongo")
MONGO_PORT = int(os.getenv("MONGO_PORT", "27017"))
MONGO_DB = os.getenv("MONGO_DB", "peliculas-proyectos")
MONGO_USER = os.getenv("MONGO_USER", "writer_user")

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "rabbitmq")
RABBITMQ_PORT = int(os.getenv("RABBITMQ_PORT", "5672"))
RABBITMQ_USER = os.getenv("RABBITMQ_USER", "data_writer")

# Cliente global único de MongoDB y bandera de índices
_mongo_client: MongoClient | None = None
_indexes_ready: bool = False


def get_db() -> Database:
    global _mongo_client
    if _mongo_client is None:
        mongo_pass = load_secret("mongo_writer_password")
        uri = f"mongodb://{MONGO_USER}:{mongo_pass}@{MONGO_HOST}:{MONGO_PORT}/{MONGO_DB}?authSource={MONGO_DB}"
        _mongo_client = MongoClient(
            uri,
            serverSelectionTimeoutMS=3000,
            maxPoolSize=50,
        )
    return _mongo_client[MONGO_DB]


def ensure_unique_review_index(db: Database) -> bool:
    """Crea el índice único sobre (user_id, movie_id) tras la curación."""
    try:
        existing = db.reviews.index_information()
        if "user_id_1_movie_id_1_unique" not in existing:
            db.reviews.create_index(
                [("user_id", 1), ("movie_id", 1)],
                unique=True,
                name="user_id_1_movie_id_1_unique",
            )
            logger.info("Índice único (user_id, movie_id) creado en reviews exitosamente")
        return True
    except DuplicateKeyError as e:
        logger.warning(
            f"No se pudo crear índice único en reviews por duplicados remanentes en el dataset: {e}"
        )
        return False
    except PyMongoError as e:
        logger.error(f"Error al intentar crear índice único en reviews: {e}")
        return False


def ensure_indexes(db: Database) -> None:
    """Crea de forma idempotente los índices necesarios verificando index_information()."""
    # 1. audit_log: índice único compuesto de idempotencia y búsqueda por tipo
    audit_indexes = db.audit_log.index_information()
    if "entity_type_1_entity_id_1_anomaly_type_1" not in audit_indexes:
        db.audit_log.create_index(
            [("entity_type", 1), ("entity_id", 1), ("anomaly_type", 1)],
            unique=True,
            name="entity_type_1_entity_id_1_anomaly_type_1",
        )
    if "anomaly_type_1__id_1" not in audit_indexes:
        db.audit_log.create_index(
            [("anomaly_type", 1), ("_id", 1)],
            name="anomaly_type_1__id_1",
        )

    # 2. reviews: índice simple sobre rating para conteos vivos rápidos
    reviews_indexes = db.reviews.index_information()
    if "rating_1" not in reviews_indexes:
        db.reviews.create_index([("rating", 1)], name="rating_1")

    # 3. movies: índice simple sobre genres
    movies_indexes = db.movies.index_information()
    if "genres_1" not in movies_indexes:
        db.movies.create_index([("genres", 1)], name="genres_1")

    # 4. reviews: índice único sólo si la curación ya fue completada (warm start)
    curation_doc = db.curation_state.find_one({"_id": "curation"})
    if curation_doc and curation_doc.get("completed") is True:
        ensure_unique_review_index(db)

    logger.info("Verificación y creación idempotente de índices en MongoDB completada")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Carga de token y conexión inicial con creación de índices
    load_cleaning_agent_token()
    global _indexes_ready
    try:
        db = get_db()
        db.command("ping")
        ensure_indexes(db)
        _indexes_ready = True
    except (PyMongoError, OSError) as e:
        logger.error(f"Error durante inicialización de índices en arranque: {e}")
        _indexes_ready = False

    # Iniciar consumidor de interacciones (§7.4, E4-P1, E4-P2, E4-P3, E4-P8)
    consumer = InteractionConsumer(db_getter=get_db)
    consumer_task = asyncio.create_task(consumer.start())

    yield

    # Cierre ordenado
    await consumer.stop()
    try:
        await asyncio.wait_for(consumer_task, timeout=2.0)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        pass

    # Cierre de MongoDB
    global _mongo_client
    if _mongo_client is not None:
        _mongo_client.close()
        _mongo_client = None


app = FastAPI(
    title="Data-Writer Service",
    version="0.2.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Healthcheck y Diagnóstico Público Interno
# ---------------------------------------------------------------------------
def check_mongo() -> dict[str, Any]:
    try:
        db = get_db()
        db.command("ping")

        # Verificar rol asignado
        conn_status = db.command("connectionStatus")
        roles = conn_status.get("authInfo", {}).get("authenticatedUserRoles", [])
        role_name = "readWrite"
        for r in roles:
            if r.get("db") == MONGO_DB:
                role_name = r.get("role", "readWrite")

        # Probar capacidad de escritura real
        test_doc = {"_probe": True, "service": "data-writer"}
        insert_res = db.service_health_probes.insert_one(test_doc)
        db.service_health_probes.delete_one({"_id": insert_res.inserted_id})

        return {
            "status": "connected",
            "role": role_name,
            "database": MONGO_DB,
            "indexes_ready": _indexes_ready,
        }
    except PyMongoError as e:
        logger.error(f"Error al conectar con MongoDB: {e}")
        return {
            "status": "disconnected",
            "error": str(e),
        }


def check_rabbitmq() -> dict[str, Any]:
    try:
        rabbit_pass = load_secret("data_writer_password")
    except Exception as e:
        logger.error(f"Error al obtener credenciales de RabbitMQ: {e}")
        return {"status": "disconnected", "error": str(e)}
    return check_rabbitmq_health(
        user=RABBITMQ_USER,
        password=rabbit_pass,
        host=RABBITMQ_HOST,
        port=RABBITMQ_PORT,
    )


@app.get("/health", response_model=HealthCheckResponse)
def health(response: Response) -> HealthCheckResponse:
    mongo_status = check_mongo()
    rabbit_status = check_rabbitmq()

    is_healthy = (
        mongo_status.get("status") == "connected"
        and rabbit_status.get("status") == "connected"
        and mongo_status.get("role") == "readWrite"
        and mongo_status.get("indexes_ready") is True
    )

    current_status = HealthStatus.HEALTHY if is_healthy else HealthStatus.UNHEALTHY
    if not is_healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return create_health_response(
        service="data-writer",
        status=current_status,
        details={
            "mongo": mongo_status,
            "rabbitmq": rabbit_status,
        },
    )


# ---------------------------------------------------------------------------
# Endpoints de Mutación Masiva (Exclusivos de cleaning-agent)
# ---------------------------------------------------------------------------
@app.post(ROUTE_MOVIES_BULK_UPDATE, response_model=FlixBulkWriteResult)
def bulk_update_movies(
    params: BulkUpdateMoviesParams,
    caller: str = Depends(require_cleaning_agent),
) -> FlixBulkWriteResult:
    """Actualización masiva de películas con modelos estrictos e idempotencia ($set)."""
    db = get_db()
    operations: list[UpdateOne] = []

    for item in params.items:
        filter_id: Any = item.id
        if ObjectId.is_valid(item.id):
            try:
                filter_id = ObjectId(item.id)
            except (InvalidId, TypeError):
                filter_id = item.id

        update_doc: dict[str, Any] = {}
        set_data = item.set.model_dump(exclude_none=True)
        if "imdb_rating" in set_data:
            set_data["imdb.rating"] = set_data.pop("imdb_rating")
        if set_data:
            update_doc["$set"] = set_data
        if item.unset:
            update_doc["$unset"] = {field: "" for field in item.unset}

        operations.append(UpdateOne({"_id": filter_id}, update_doc))

    try:
        res = db.movies.bulk_write(operations, ordered=False)
        return FlixBulkWriteResult(
            matched_count=res.matched_count,
            modified_count=res.modified_count,
            errors=[],
        )
    except BulkWriteError as bwe:
        logger.warning(f"Error parcial en bulk_update_movies: {bwe.details}")
        matched = bwe.details.get("nMatched", 0)
        modified = bwe.details.get("nModified", 0)
        write_errors = bwe.details.get("writeErrors", [])
        return FlixBulkWriteResult(
            matched_count=matched,
            modified_count=modified,
            errors=write_errors,
        )


@app.post(ROUTE_REVIEWS_BULK_UPDATE, response_model=FlixBulkWriteResult)
def bulk_update_reviews(
    params: BulkUpdateReviewsParams,
    caller: str = Depends(require_cleaning_agent),
) -> FlixBulkWriteResult:
    """Actualización masiva de reseñas saneadas con modelos estrictos."""
    db = get_db()
    operations: list[UpdateOne] = []

    for item in params.items:
        filter_id: Any = item.id
        if ObjectId.is_valid(item.id):
            try:
                filter_id = ObjectId(item.id)
            except (InvalidId, TypeError):
                filter_id = item.id

        update_doc: dict[str, Any] = {}
        if item.set is not None:
            set_data = item.set.model_dump(exclude_none=True)
            # Asegurar tipo ObjectId en movie_id si es convertible
            if "movie_id" in set_data and ObjectId.is_valid(set_data["movie_id"]):
                set_data["movie_id"] = ObjectId(set_data["movie_id"])
            if set_data:
                update_doc["$set"] = set_data

        if item.unset:
            update_doc["$unset"] = {field: "" for field in item.unset}

        if update_doc:
            operations.append(UpdateOne({"_id": filter_id}, update_doc))

    try:
        res = db.reviews.bulk_write(operations, ordered=False)
        return FlixBulkWriteResult(
            matched_count=res.matched_count,
            modified_count=res.modified_count,
            errors=[],
        )
    except BulkWriteError as bwe:
        logger.warning(f"Error parcial en bulk_update_reviews: {bwe.details}")
        matched = bwe.details.get("nMatched", 0)
        modified = bwe.details.get("nModified", 0)
        write_errors = bwe.details.get("writeErrors", [])
        return FlixBulkWriteResult(
            matched_count=matched,
            modified_count=modified,
            errors=write_errors,
        )


@app.post(ROUTE_REVIEWS_UPDATE_BY_FILTER, response_model=RepointResult)
def repoint_reviews(
    params: RepointReviewsParams,
    caller: str = Depends(require_cleaning_agent),
) -> RepointResult:
    """Reapunta reseñas de películas duplicadas a su versión canónica mediante update_many."""
    db = get_db()
    total_repointed = 0
    details: list[dict[str, Any]] = []

    for mapping in params.mappings:
        old_id: Any = mapping.old_movie_id
        if ObjectId.is_valid(mapping.old_movie_id):
            try:
                old_id = ObjectId(mapping.old_movie_id)
            except (InvalidId, TypeError):
                old_id = mapping.old_movie_id

        canonical_id: Any = mapping.canonical_movie_id
        if ObjectId.is_valid(mapping.canonical_movie_id):
            try:
                canonical_id = ObjectId(mapping.canonical_movie_id)
            except (InvalidId, TypeError):
                canonical_id = mapping.canonical_movie_id

        res = db.reviews.update_many(
            {"movie_id": old_id},
            {"$set": {"movie_id": canonical_id}},
        )
        total_repointed += res.modified_count
        details.append(
            {
                "old_movie_id": mapping.old_movie_id,
                "canonical_movie_id": mapping.canonical_movie_id,
                "repointed_count": res.modified_count,
            }
        )

    return RepointResult(
        total_mappings_processed=len(params.mappings),
        reviews_repointed_count=total_repointed,
        details=details,
    )


@app.post(ROUTE_DELETE_ENTITIES, response_model=DeleteResult)
def delete_entities(
    params: DeleteEntitiesParams,
    caller: str = Depends(require_cleaning_agent),
) -> DeleteResult:
    """Eliminación masiva de entidades por ID sin cascada e idempotente."""
    db = get_db()
    collection = db.movies if params.entity_type == "movie" else db.reviews

    candidate_ids: list[Any] = []
    for entity_id in params.ids:
        candidate_ids.append(entity_id)
        if ObjectId.is_valid(entity_id):
            try:
                candidate_ids.append(ObjectId(entity_id))
            except (InvalidId, TypeError):
                pass

    res = collection.delete_many({"_id": {"$in": candidate_ids}})
    return DeleteResult(deleted_count=res.deleted_count)


# ---------------------------------------------------------------------------
# Estado de Curación y Auditoría Idempotente (§4.B y §5.3)
# ---------------------------------------------------------------------------
@app.post(ROUTE_CURATION_STATE)
def update_curation_state(
    state: CurationState,
    caller: str = Depends(require_cleaning_agent),
) -> dict[str, Any]:
    """Persiste el singleton de curación; rechaza (409) revertir de completed=True hacia atrás."""
    db = get_db()
    current = db.curation_state.find_one({"_id": "curation"})

    if current and current.get("completed") is True and state.completed is False:
        logger.warning("Intento rechazado de revertir curación completed=True a completed=False")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No se puede revertir un estado ya completado (protección warm start)",
        )

    data = state.model_dump()
    data["_id"] = "curation"
    db.curation_state.update_one({"_id": "curation"}, {"$set": data}, upsert=True)

    # Si se marcó la curación como finalizada, crear índice único en reviews
    if state.completed is True:
        ensure_unique_review_index(db)

    return {"status": "ok", "completed": state.completed, "phase": state.phase}


@app.post(ROUTE_AUDIT_BATCH, response_model=AuditBatchResult)
def save_audit_batch(
    entries: list[AuditEntry],
    caller: str = Depends(require_cleaning_agent),
) -> AuditBatchResult:
    """Guarda lote de auditoría usando $setOnInsert para no pisar el 'before' original."""
    if len(entries) > MAX_BATCH_SIZE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Lote excede tamaño máximo de {MAX_BATCH_SIZE} elementos",
        )

    if not entries:
        return AuditBatchResult(saved_count=0, already_present_count=0)

    db = get_db()
    operations: list[UpdateOne] = []

    for entry in entries:
        doc = entry.model_dump()
        doc["entity_id"] = str(entry.entity_id)
        filter_doc = {
            "entity_type": entry.entity_type,
            "entity_id": str(entry.entity_id),
            "anomaly_type": entry.anomaly_type,
        }
        # $setOnInsert: la primera escritura gana; reintentos no tocan el documento
        operations.append(UpdateOne(filter_doc, {"$setOnInsert": doc}, upsert=True))

    try:
        res = db.audit_log.bulk_write(operations, ordered=False)
        saved = res.upserted_count
        already_present = len(entries) - saved
        return AuditBatchResult(saved_count=saved, already_present_count=already_present)
    except BulkWriteError as bwe:
        # Si ocurren errores de clave duplicada por concurrencia, tratarlos como ya existentes
        write_errors = bwe.details.get("writeErrors", [])
        dup_keys = sum(1 for err in write_errors if err.get("code") == 11000)
        saved = bwe.details.get("nUpserted", 0)
        already_present = len(entries) - saved
        logger.info(
            f"Lote de auditoría con {dup_keys} claves duplicadas tratadas como ya presentes"
        )
        return AuditBatchResult(saved_count=saved, already_present_count=already_present)
