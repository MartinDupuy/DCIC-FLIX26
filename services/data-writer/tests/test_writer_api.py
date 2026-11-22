from unittest.mock import MagicMock

import auth
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from main import app, ensure_indexes
from pymongo.errors import BulkWriteError, PyMongoError

client = TestClient(app)

MOCK_CLEANING_TOKEN = "secret_cleaning_token"
CLEANING_HEADERS = {"Authorization": f"Bearer {MOCK_CLEANING_TOKEN}"}


@pytest.fixture(autouse=True)
def setup_auth(monkeypatch):
    """Configura el token de cleaning_agent para las pruebas."""
    monkeypatch.setattr(auth, "load_cleaning_agent_token", lambda: MOCK_CLEANING_TOKEN)


# ---------------------------------------------------------------------------
# 1. Pruebas de RBAC y Autenticación
# ---------------------------------------------------------------------------
def test_endpoints_require_auth():
    """Sin header Authorization devuelve 401 con WWW-Authenticate Bearer."""
    resp = client.post("/movies/bulk-update", json={"items": []})
    assert resp.status_code == 401
    assert "Bearer" in resp.headers.get("www-authenticate", "")


def test_endpoints_reject_invalid_or_foreign_token():
    """Un token inválido o de otro servicio devuelve 403 Forbidden."""
    headers = {"Authorization": "Bearer foreign_token_catalog"}
    resp = client.post("/movies/bulk-update", json={"items": []}, headers=headers)
    assert resp.status_code == 403
    assert "Acceso exclusivo para cleaning-agent" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 2. Pruebas de Healthcheck
# ---------------------------------------------------------------------------
def test_health_success(monkeypatch):
    """Healthcheck devuelve 200 si Mongo y RabbitMQ están operativos y rol es readWrite."""
    monkeypatch.setattr("main.load_secret", lambda name: "mock_secret")
    mock_db = MagicMock()
    mock_db.command.side_effect = lambda cmd: (
        {"ok": 1}
        if cmd == "ping"
        else {
            "authInfo": {
                "authenticatedUserRoles": [{"role": "readWrite", "db": "peliculas-proyectos"}]
            }
        }
    )
    mock_insert = MagicMock()
    mock_insert.inserted_id = ObjectId()
    mock_db.service_health_probes.insert_one.return_value = mock_insert
    mock_db.service_health_probes.delete_one.return_value = None

    monkeypatch.setattr("main.get_db", lambda: mock_db)
    monkeypatch.setattr("main._indexes_ready", True)
    monkeypatch.setattr(
        "main.check_rabbitmq",
        lambda: {"status": "connected", "user": "data_writer"},
    )

    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["details"]["mongo"]["role"] == "readWrite"
    assert data["details"]["mongo"]["indexes_ready"] is True


def test_health_fails_when_mongo_disconnected(monkeypatch):
    """Healthcheck devuelve 503 si Mongo no responde."""
    mock_db = MagicMock()
    mock_db.command.side_effect = PyMongoError("Connection timeout")
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    resp = client.get("/health")
    assert resp.status_code == 503
    data = resp.json()
    assert data["status"] == "unhealthy"
    assert data["details"]["mongo"]["status"] == "disconnected"


def test_health_fails_when_rabbitmq_disconnected(monkeypatch):
    """Healthcheck devuelve 503 si RabbitMQ no responde."""
    mock_db = MagicMock()
    mock_db.command.return_value = {"ok": 1}
    mock_db.command.side_effect = lambda cmd: (
        {"ok": 1}
        if cmd == "ping"
        else {
            "authInfo": {
                "authenticatedUserRoles": [{"role": "readWrite", "db": "peliculas-proyectos"}]
            }
        }
    )
    mock_insert = MagicMock()
    mock_insert.inserted_id = ObjectId()
    mock_db.service_health_probes.insert_one.return_value = mock_insert
    mock_db.service_health_probes.delete_one.return_value = None

    monkeypatch.setattr("main.get_db", lambda: mock_db)
    monkeypatch.setattr("main._indexes_ready", True)
    monkeypatch.setattr(
        "main.check_rabbitmq",
        lambda: {"status": "disconnected", "error": "RabbitMQ down"},
    )

    resp = client.get("/health")
    assert resp.status_code == 503
    data = resp.json()
    assert data["status"] == "unhealthy"
    assert data["details"]["rabbitmq"]["status"] == "disconnected"


# ---------------------------------------------------------------------------
# 3. Pruebas de Mutación Masiva de Películas y Reseñas
# ---------------------------------------------------------------------------
def test_bulk_update_movies_success(monkeypatch):
    oid = str(ObjectId())
    mock_db = MagicMock()
    mock_res = MagicMock()
    mock_res.matched_count = 1
    mock_res.modified_count = 1
    mock_db.movies.bulk_write.return_value = mock_res
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    payload = {
        "items": [
            {
                "id": oid,
                "set": {"title": "Fixed Title", "year": 2020, "imdb_rating": 8.5},
                "unset": ["runtime", "imdb.rating"],
            }
        ]
    }
    resp = client.post("/movies/bulk-update", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert data["matched_count"] == 1
    assert data["modified_count"] == 1
    assert data["errors"] == []

    # Verificar que se llamó con UpdateOne con ObjectId y $set / $unset
    ops = mock_db.movies.bulk_write.call_args[0][0]
    assert len(ops) == 1
    update_op = ops[0]
    assert update_op._filter == {"_id": ObjectId(oid)}
    assert update_op._doc["$set"]["title"] == "Fixed Title"
    assert update_op._doc["$set"]["year"] == 2020
    assert update_op._doc["$set"]["imdb.rating"] == 8.5
    assert "imdb_rating" not in update_op._doc["$set"]
    assert "runtime" in update_op._doc["$unset"]
    assert "imdb.rating" in update_op._doc["$unset"]


def test_bulk_update_movies_partial_error(monkeypatch):
    """En caso de BulkWriteError, no revienta con 500 sino que devuelve resultados parciales."""
    mock_db = MagicMock()
    error_details = {
        "nMatched": 2,
        "nModified": 1,
        "writeErrors": [{"index": 0, "code": 11000, "errmsg": "Duplicate key"}],
    }
    mock_db.movies.bulk_write.side_effect = BulkWriteError(error_details)
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    payload = {
        "items": [
            {"id": str(ObjectId()), "set": {"title": "A"}},
            {"id": str(ObjectId()), "set": {"title": "B"}},
        ]
    }
    resp = client.post("/movies/bulk-update", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert data["matched_count"] == 2
    assert data["modified_count"] == 1
    assert len(data["errors"]) == 1


def test_bulk_update_reviews_converts_movie_id(monkeypatch):
    """Valida que bulk_update_reviews convierta movie_id en ObjectId si es válido."""
    mock_db = MagicMock()
    mock_res = MagicMock()
    mock_res.matched_count = 1
    mock_res.modified_count = 1
    mock_db.reviews.bulk_write.return_value = mock_res
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    review_oid = str(ObjectId())
    movie_oid = str(ObjectId())
    payload = {
        "items": [
            {
                "id": review_oid,
                "set": {"movie_id": movie_oid, "rating": 4},
            }
        ]
    }
    resp = client.post("/reviews/bulk-update", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    ops = mock_db.reviews.bulk_write.call_args[0][0]
    set_doc = ops[0]._doc["$set"]
    assert set_doc["movie_id"] == ObjectId(movie_oid)
    assert set_doc["rating"] == 4


def test_bulk_update_reviews_with_unset(monkeypatch):
    """Valida que bulk_update_reviews soporte operaciones $unset para campos permitidos."""
    mock_db = MagicMock()
    mock_res = MagicMock()
    mock_res.matched_count = 1
    mock_res.modified_count = 1
    mock_db.reviews.bulk_write.return_value = mock_res
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    review_oid = str(ObjectId())
    payload = {
        "items": [
            {
                "id": review_oid,
                "unset": ["date"],
            }
        ]
    }
    resp = client.post("/reviews/bulk-update", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    ops = mock_db.reviews.bulk_write.call_args[0][0]
    update_doc = ops[0]._doc
    assert "$unset" in update_doc
    assert update_doc["$unset"] == {"date": ""}
    assert "$set" not in update_doc


# ---------------------------------------------------------------------------
# 4. Pruebas de Reapuntado (Repoint Reviews)
# ---------------------------------------------------------------------------
def test_repoint_reviews_success(monkeypatch):
    mock_db = MagicMock()
    mock_res = MagicMock()
    mock_res.modified_count = 5
    mock_db.reviews.update_many.return_value = mock_res
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    old_id = str(ObjectId())
    canon_id = str(ObjectId())
    payload = {"mappings": [{"old_movie_id": old_id, "canonical_movie_id": canon_id}]}
    resp = client.post("/reviews/update-by-filter", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_mappings_processed"] == 1
    assert data["reviews_repointed_count"] == 5
    assert data["details"][0]["repointed_count"] == 5

    # Verificar filtro de update_many
    call_args = mock_db.reviews.update_many.call_args[0]
    assert call_args[0] == {"movie_id": ObjectId(old_id)}
    assert call_args[1] == {"$set": {"movie_id": ObjectId(canon_id)}}


def test_repoint_reviews_rejects_duplicate_old_id():
    """Rechaza mappings con old_movie_id duplicado (422)."""
    oid1 = str(ObjectId())
    oid2 = str(ObjectId())
    oid3 = str(ObjectId())
    payload = {
        "mappings": [
            {"old_movie_id": oid1, "canonical_movie_id": oid2},
            {"old_movie_id": oid1, "canonical_movie_id": oid3},
        ]
    }
    resp = client.post("/reviews/update-by-filter", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 422


def test_repoint_reviews_rejects_chained_mappings():
    """Rechaza cadenas A -> B y B -> C (422)."""
    oid_a = str(ObjectId())
    oid_b = str(ObjectId())
    oid_c = str(ObjectId())
    payload = {
        "mappings": [
            {"old_movie_id": oid_a, "canonical_movie_id": oid_b},
            {"old_movie_id": oid_b, "canonical_movie_id": oid_c},
        ]
    }
    resp = client.post("/reviews/update-by-filter", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# 5. Pruebas de Eliminación de Entidades
# ---------------------------------------------------------------------------
def test_delete_entities(monkeypatch):
    mock_db = MagicMock()
    mock_res = MagicMock()
    mock_res.deleted_count = 3
    mock_db.movies.delete_many.return_value = mock_res
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    oid = str(ObjectId())
    payload = {"entity_type": "movie", "ids": [oid, "str_id_123"]}
    resp = client.post("/entities/delete", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert data["deleted_count"] == 3

    call_filter = mock_db.movies.delete_many.call_args[0][0]
    # Comprobar que candidate_ids incluye tanto string como ObjectId para el id válido
    in_list = call_filter["_id"]["$in"]
    assert ObjectId(oid) in in_list
    assert oid in in_list
    assert "str_id_123" in in_list


# ---------------------------------------------------------------------------
# 6. Pruebas de Curation State y Protección de Warm Start
# ---------------------------------------------------------------------------
def test_curation_state_update_creates_index_on_completed(monkeypatch):
    mock_db = MagicMock()
    mock_db.curation_state.find_one.return_value = {"_id": "curation", "completed": False}
    mock_db.reviews.index_information.return_value = {}
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    payload = {"completed": True, "phase": "indexing"}
    resp = client.post("/curation-state", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["completed"] is True

    # Verificar que intentó crear el índice único
    mock_db.reviews.create_index.assert_called_once()


def test_curation_state_rejects_reverting_completed_state(monkeypatch):
    """Rechaza con 409 intentar pasar de completed=True a completed=False."""
    mock_db = MagicMock()
    mock_db.curation_state.find_one.return_value = {"_id": "curation", "completed": True}
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    payload = {"completed": False, "phase": "cleaning"}
    resp = client.post("/curation-state", json=payload, headers=CLEANING_HEADERS)
    assert resp.status_code == 409
    assert "protección warm start" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 7. Pruebas de Auditoría Idempotente ($setOnInsert)
# ---------------------------------------------------------------------------
def test_audit_batch_idempotent(monkeypatch):
    mock_db = MagicMock()
    mock_res = MagicMock()
    mock_res.upserted_count = 1
    mock_db.audit_log.bulk_write.return_value = mock_res
    monkeypatch.setattr("main.get_db", lambda: mock_db)

    entry1 = {
        "entity_type": "movie",
        "entity_id": "mov_1",
        "anomaly_type": "duplicate_movie",
        "description": "Película duplicada consolidada",
        "before": {"title": "Old"},
        "after": {"title": "New"},
    }
    entry2 = {
        "entity_type": "review",
        "entity_id": "rev_1",
        "anomaly_type": "missing_rating",
        "description": "Rating faltante imputado",
        "before": {"rating": None},
        "after": {"rating": 4},
    }

    resp = client.post("/audit/batch", json=[entry1, entry2], headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    data = resp.json()
    assert data["saved_count"] == 1
    assert data["already_present_count"] == 1

    ops = mock_db.audit_log.bulk_write.call_args[0][0]
    assert len(ops) == 2
    # Comprobar que usa $setOnInsert y upsert=True
    assert "$setOnInsert" in ops[0]._doc
    assert ops[0]._upsert is True


def test_audit_batch_empty():
    resp = client.post("/audit/batch", json=[], headers=CLEANING_HEADERS)
    assert resp.status_code == 200
    assert resp.json() == {"saved_count": 0, "already_present_count": 0}


def test_audit_batch_exceeds_max_batch_size():
    from flix_common.contracts.data_reader import MAX_BATCH_SIZE

    entry = {
        "entity_type": "movie",
        "entity_id": "mov_1",
        "anomaly_type": "duplicate_movie",
        "description": "desc",
    }
    entries = [entry] * (MAX_BATCH_SIZE + 1)
    resp = client.post("/audit/batch", json=entries, headers=CLEANING_HEADERS)
    assert resp.status_code == 422
    assert "Lote excede tamaño máximo" in resp.json()["detail"]


# ---------------------------------------------------------------------------
# 8. Pruebas de Creación Idempotente de Índices (Cold Start vs Warm Start)
# ---------------------------------------------------------------------------
def test_ensure_indexes_cold_start():
    mock_db = MagicMock()
    mock_db.audit_log.index_information.return_value = {}
    mock_db.reviews.index_information.return_value = {}
    mock_db.movies.index_information.return_value = {}
    # Cold start: curation_state no completado
    mock_db.curation_state.find_one.return_value = {"_id": "curation", "completed": False}

    ensure_indexes(mock_db)

    # Verifica creación de índices básicos
    assert mock_db.audit_log.create_index.call_count == 2
    assert mock_db.reviews.create_index.call_count == 1  # Solo rating_1
    assert mock_db.movies.create_index.call_count == 1  # Solo genres_1


def test_ensure_indexes_warm_start():
    mock_db = MagicMock()
    mock_db.audit_log.index_information.return_value = {}
    mock_db.reviews.index_information.return_value = {}
    mock_db.movies.index_information.return_value = {}
    # Warm start: curation_state completado
    mock_db.curation_state.find_one.return_value = {"_id": "curation", "completed": True}

    ensure_indexes(mock_db)

    # Verifica que además de rating_1, se creó el índice único en reviews
    assert mock_db.reviews.create_index.call_count == 2
