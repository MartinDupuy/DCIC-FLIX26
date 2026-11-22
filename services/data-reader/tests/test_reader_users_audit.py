import auth
import pytest
from bson import ObjectId
from fastapi.testclient import TestClient
from main import (
    app,
    get_cached_audit_summary,
    get_cached_users,
    invalidate_audit_cache,
    invalidate_users_cache,
)
from pymongo.errors import ConnectionFailure

client = TestClient(app)

MOCK_TOKENS = {
    "catalog": "cat_token",
    "recommender": "rec_token",
    "user_service": "usr_token",
    "cleaning_agent": "clean_token",
}


@pytest.fixture(autouse=True)
def setup_tokens(monkeypatch):
    monkeypatch.setattr(auth, "load_service_tokens", lambda: MOCK_TOKENS)
    invalidate_users_cache()
    invalidate_audit_cache()


def test_users_aggregation_and_caching(monkeypatch):
    call_count = {"aggregate": 0}

    mock_db_users = [
        {
            "_id": "usr_0001",
            "user_name": "Alice Wonderland",
            "user_email": "alice@example.com",
            "reviews_count": 15,
        },
        {
            "_id": "usr_0002",
            "user_name": "Bob Builder",
            "user_email": "bob@example.com",
            "reviews_count": 8,
        },
        {
            "_id": "usr_0100",
            "user_name": "Charlie Chaplin",
            "user_email": "charlie@example.com",
            "reviews_count": 22,
        },
    ]

    class FakeCol:
        def aggregate(self, pipeline, maxTimeMS=None):
            call_count["aggregate"] += 1
            # Verificar que el pipeline excluya user_id nulo y vacío
            assert None in pipeline[0]["$match"]["user_id"]["$nin"]
            assert "" in pipeline[0]["$match"]["user_id"]["$nin"]
            return [d.copy() for d in mock_db_users]

    class FakeDb:
        reviews = FakeCol()

    db = FakeDb()
    current_time = 1000.0

    # 1. Primera llamada: debe ejecutar agregación
    users1 = get_cached_users(db, time_fn=lambda: current_time)
    assert len(users1) == 3
    assert call_count["aggregate"] == 1
    assert users1[0].user_id == "usr_0001"
    assert users1[0].reviews_count == 15

    # 2. Segunda llamada dentro del TTL (40s después): usa caché, NO agrega de nuevo
    current_time += 40.0
    users2 = get_cached_users(db, time_fn=lambda: current_time)
    assert len(users2) == 3
    assert call_count["aggregate"] == 1

    # 3. Tercera llamada tras expiración de TTL (65s después): vuelve a agregar
    current_time += 25.0  # total 65s > 60s
    users3 = get_cached_users(db, time_fn=lambda: current_time)
    assert len(users3) == 3
    assert call_count["aggregate"] == 2

    # 4. Invalidación manual: fuerza agregación inmediata
    invalidate_users_cache()
    users4 = get_cached_users(db, time_fn=lambda: current_time)
    assert len(users4) == 3
    assert call_count["aggregate"] == 3


def test_users_endpoint_search_and_pagination(monkeypatch):
    mock_users = [
        {
            "_id": "usr_0001",
            "user_name": "Alice Wonderland",
            "user_email": "alice@example.com",
            "reviews_count": 10,
        },
        {
            "_id": "usr_0002",
            "user_name": "Bob Marley",
            "user_email": "bob@example.com",
            "reviews_count": 5,
        },
        {
            "_id": "usr_0010",
            "user_name": "David Bowie",
            "user_email": "david@example.com",
            "reviews_count": 20,
        },
        {
            "_id": "usr_0100",
            "user_name": "Alice Cooper",
            "user_email": "cooper@example.com",
            "reviews_count": 12,
        },
    ]

    class FakeCol:
        def aggregate(self, pipeline, maxTimeMS=None):
            return [d.copy() for d in mock_users]

    class FakeDb:
        reviews = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer usr_token"}

    # Búsqueda por prefijo de user_id
    resp = client.get("/users?q=usr_00", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 3  # usr_0001, usr_0002, usr_0010
    assert len(data["items"]) == 3

    # Búsqueda por subcadena de user_name insensible a mayúsculas
    resp_name = client.get("/users?q=alice", headers=headers)
    assert resp_name.status_code == 200
    data_name = resp_name.json()
    assert data_name["total"] == 2  # Alice Wonderland, Alice Cooper

    # Búsqueda NO busca por user_email (privacidad UI)
    resp_email = client.get("/users?q=example.com", headers=headers)
    assert resp_email.status_code == 200
    assert resp_email.json()["total"] == 0

    # Paginación
    resp_paged = client.get("/users?page=2&page_size=2", headers=headers)
    assert resp_paged.status_code == 200
    paged_data = resp_paged.json()
    assert paged_data["total"] == 4
    assert paged_data["page"] == 2
    assert paged_data["page_size"] == 2
    assert paged_data["total_pages"] == 2
    assert len(paged_data["items"]) == 2
    assert paged_data["items"][0]["user_id"] == "usr_0010"


def test_get_user_by_id_found_and_not_found(monkeypatch):
    mock_users = [
        {"_id": "usr_0001", "user_name": "Alice", "user_email": "alice@ex.com", "reviews_count": 4},
    ]

    class FakeCol:
        def aggregate(self, pipeline, maxTimeMS=None):
            return [d.copy() for d in mock_users]

        def find_one(self, query):
            if query.get("user_id") == "usr_0001":
                return {"_id": ObjectId(), "user_id": "usr_0001", "user_name": "Alice"}
            return None

        def count_documents(self, query):
            return 4 if query.get("user_id") == "usr_0001" else 0

    class FakeDb:
        reviews = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer usr_token"}

    # Usuario existente
    resp_found = client.get("/users/usr_0001", headers=headers)
    assert resp_found.status_code == 200
    assert resp_found.json()["user_id"] == "usr_0001"

    # Usuario inexistente -> 404
    resp_not_found = client.get("/users/usr_9999", headers=headers)
    assert resp_not_found.status_code == 404
    assert "no encontrado" in resp_not_found.json()["detail"]


def test_get_reviews_by_user(monkeypatch):
    mock_reviews = [
        {
            "_id": ObjectId(),
            "movie_id": str(ObjectId()),
            "user_id": "usr_0001",
            "rating": 5,
            "comment": "Great!",
        },
        {
            "_id": ObjectId(),
            "movie_id": str(ObjectId()),
            "user_id": "usr_0001",
            "rating": 4,
            "comment": "Good",
        },
    ]

    class FakeCol:
        def find(self, query):
            class FakeCursor:
                def sort(self, *a, **k):
                    return self

                def skip(self, *a, **k):
                    return self

                def limit(self, *a, **k):
                    return [d.copy() for d in mock_reviews]

            return FakeCursor()

        def count_documents(self, query):
            return len(mock_reviews)

    class FakeDb:
        reviews = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer usr_token"}
    resp = client.get("/users/usr_0001/reviews", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 2
    assert len(data["items"]) == 2


def test_curation_state_default_when_missing(monkeypatch):
    class FakeCol:
        def find_one(self, query):
            return None  # Documento no existe aún en arranque en frío

    class FakeDb:
        curation_state = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_token"}
    resp = client.get("/curation-state", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["completed"] is False
    assert data["phase"] == "cleaning"


def test_curation_state_persisted(monkeypatch):
    class FakeCol:
        def find_one(self, query):
            return {
                "_id": "curation",
                "completed": True,
                "phase": "ready",
                "started_at": "2026-11-20T10:00:00Z",
                "completed_at": "2026-11-20T10:05:00Z",
                "metrics": {"total_movies": 19842},
            }

    class FakeDb:
        curation_state = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_token"}
    resp = client.get("/curation-state", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["completed"] is True
    assert data["phase"] == "ready"


def test_curation_state_mongo_error_returns_503(monkeypatch):
    class FakeCol:
        def find_one(self, query):
            raise ConnectionFailure("Mongo server down")

    class FakeDb:
        curation_state = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_token"}
    resp = client.get("/curation-state", headers=headers)
    assert resp.status_code == 503
    assert "Base de datos no disponible" in resp.json()["detail"]


def test_audit_summary_aggregation_and_caching(monkeypatch):
    call_count = {"aggregate": 0, "count_documents": 0}

    mock_breakdown = [
        {
            "_id": {
                "anomaly_type": "invalid_year",
                "entity_type": "movie",
                "imputation_method": None,
            },
            "count": 150,
        },
        {
            "_id": {
                "anomaly_type": "unformatted_genres",
                "entity_type": "movie",
                "imputation_method": None,
            },
            "count": 80,
        },
        {
            "_id": {
                "anomaly_type": "imputed_rating",
                "entity_type": "review",
                "imputation_method": "llm",
            },
            "count": 5,
        },
    ]

    class FakeReviewsCol:
        def count_documents(self, query):
            call_count["count_documents"] += 1
            assert query == {"rating": None}
            return 42

    class FakeAuditCol:
        def aggregate(self, pipeline, maxTimeMS=None):
            call_count["aggregate"] += 1
            group_spec = pipeline[0]["$group"]["_id"]
            assert group_spec == {
                "anomaly_type": "$anomaly_type",
                "entity_type": "$entity_type",
                "imputation_method": "$imputation_method",
            }
            return [d.copy() for d in mock_breakdown]

    class FakeDb:
        reviews = FakeReviewsCol()
        audit_log = FakeAuditCol()

    db = FakeDb()
    current_time = 2000.0

    # 1. Primera llamada: ejecuta 1 agregación cruzada y 1 count_documents
    summary1 = get_cached_audit_summary(db, time_fn=lambda: current_time)
    assert summary1.total_anomalies == 235
    assert summary1.unresolvable_reviews_count == 42
    assert summary1.by_type["invalid_year"] == 150
    assert summary1.by_type["unformatted_genres"] == 80
    assert summary1.by_type["imputed_rating"] == 5
    assert summary1.by_entity["movie"] == 230
    assert summary1.by_entity["review"] == 5
    assert len(summary1.breakdown) == 3
    assert summary1.breakdown[2].anomaly_type == "imputed_rating"
    assert summary1.breakdown[2].imputation_method == "llm"
    assert summary1.breakdown[2].count == 5
    assert call_count["count_documents"] == 1
    assert call_count["aggregate"] == 1

    # 2. Segunda llamada dentro del TTL (3s después): usa caché
    current_time += 3.0
    summary2 = get_cached_audit_summary(db, time_fn=lambda: current_time)
    assert summary2.total_anomalies == 235
    assert call_count["aggregate"] == 1

    # 3. Tercera llamada tras 6s (> 5s TTL): vuelve a calcular
    current_time += 3.5
    summary3 = get_cached_audit_summary(db, time_fn=lambda: current_time)
    assert summary3.total_anomalies == 235
    assert call_count["aggregate"] == 2


def test_audit_details_cursor_pagination(monkeypatch):
    oid1 = ObjectId()
    oid2 = ObjectId()
    mock_audit = [
        {
            "_id": oid1,
            "anomaly_type": "dirty_year",
            "entity_type": "movie",
            "entity_id": "123",
            "description": "Fixed year",
        },
        {
            "_id": oid2,
            "anomaly_type": "dirty_year",
            "entity_type": "movie",
            "entity_id": "456",
            "description": "Fixed year 2",
        },
    ]

    class FakeCol:
        def find(self, query):
            class FakeCursor:
                def sort(self, *a, **k):
                    return self

                def limit(self, limit_val):
                    return [d.copy() for d in mock_audit[:limit_val]]

            return FakeCursor()

    class FakeDb:
        audit_log = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    headers = {"Authorization": "Bearer cat_token"}

    resp = client.get("/audit/details?anomaly_type=dirty_year&limit=1", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["items"]) == 1
    assert data["items"][0]["id"] == str(oid1)
    assert data["next_cursor"] is not None
