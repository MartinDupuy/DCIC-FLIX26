import auth
import pytest
from auth import ENDPOINT_SCOPES
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

MOCK_TOKENS = {
    "catalog": "cat_token_123",
    "recommender": "rec_token_123",
    "user_service": "usr_token_123",
    "cleaning_agent": "clean_token_123",
}


@pytest.fixture(autouse=True)
def setup_tokens(monkeypatch):
    monkeypatch.setattr(auth, "load_service_tokens", lambda: MOCK_TOKENS)


def test_health_without_auth(monkeypatch):
    # /health debe responder sin requerir token
    monkeypatch.setattr(
        "main.check_mongo",
        lambda: {"status": "connected", "role": "read", "database": "peliculas-proyectos"},
    )
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["service"] == "data-reader"


def test_docs_and_openapi_disabled():
    # openapi y docs deben estar deshabilitados
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404


def test_endpoint_requires_auth():
    # Sin cabecera Authorization da 401
    resp = client.get("/movies")
    assert resp.status_code == 401
    assert "Bearer" in resp.headers.get("WWW-Authenticate", "")


def test_endpoint_invalid_token():
    # Token inexistente da 403
    resp = client.get("/movies", headers={"Authorization": "Bearer wrong_token"})
    assert resp.status_code == 403


@pytest.mark.parametrize(
    ("caller", "expected_users_status", "expected_audit_status"),
    [
        ("user_service", 200, 403),
        ("catalog", 403, 200),
        ("recommender", 403, 403),
        ("cleaning_agent", 403, 200),
    ],
)
def test_rbac_table_users_and_audit(
    monkeypatch, caller, expected_users_status, expected_audit_status
):
    # Mock base para que si pasa el auth retorne algo válido
    class FakeCol:
        def aggregate(self, pipeline, **kwargs):
            return []

        def count_documents(self, query):
            return 0

        def find(self, query, *args, **kwargs):
            class FakeCursor:
                def sort(self, *a, **k):
                    return self

                def limit(self, *a, **k):
                    return []

                def skip(self, *a, **k):
                    return self

            return FakeCursor()

        def find_one(self, *a, **k):
            return None

    class FakeDb:
        reviews = FakeCol()
        audit_log = FakeCol()
        curation_state = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    monkeypatch.setattr("main._users_cache", None)
    monkeypatch.setattr("main._audit_summary_cache", None)

    token = MOCK_TOKENS[caller]
    headers = {"Authorization": f"Bearer {token}"}

    # Probar /users
    resp_users = client.get("/users", headers=headers)
    assert resp_users.status_code == expected_users_status, (
        f"Caller '{caller}' esperado {expected_users_status} en /users, "
        f"obtuvo {resp_users.status_code}"
    )

    # Probar /audit/summary
    resp_audit = client.get("/audit/summary", headers=headers)
    assert resp_audit.status_code == expected_audit_status, (
        f"Caller '{caller}' esperado {expected_audit_status} en /audit/summary, "
        f"obtuvo {resp_audit.status_code}"
    )


def test_rbac_matrix_complete_coverage():
    # Verificar que todas las rutas principales de data-reader estén en ENDPOINT_SCOPES
    expected_endpoints = {
        "GET:/movies",
        "POST:/movies/batch",
        "GET:/movies/{movie_id}",
        "GET:/movies/count",
        "GET:/genres",
        "GET:/reviews",
        "POST:/reviews/batch",
        "GET:/reviews/count",
        "GET:/movies/{movie_id}/reviews",
        "GET:/users",
        "GET:/users/{user_id}",
        "GET:/users/{user_id}/reviews",
        "GET:/curation-state",
        "GET:/audit/summary",
        "GET:/audit/details",
    }
    for ep in expected_endpoints:
        assert ep in ENDPOINT_SCOPES, f"Ruta {ep} no encontrada en ENDPOINT_SCOPES"


def test_check_mongo_healthy_read_role(monkeypatch):
    from main import check_mongo

    insert_called = False

    class FakeCol:
        def find_one(self):
            return {"_id": "test"}

        def insert_one(self, doc):
            nonlocal insert_called
            insert_called = True

    class FakeDb:
        movies = FakeCol()

        def command(self, cmd):
            if cmd == "ping":
                return {"ok": 1}
            if cmd == "connectionStatus":
                return {
                    "authInfo": {
                        "authenticatedUserRoles": [{"role": "read", "db": "peliculas-proyectos"}]
                    }
                }
            return {}

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    res = check_mongo()
    assert res["status"] == "connected"
    assert res["role"] == "read"
    assert insert_called is False


def test_check_mongo_degraded_readwrite_role(monkeypatch):
    from main import check_mongo

    insert_called = False

    class FakeCol:
        def find_one(self):
            return {"_id": "test"}

        def insert_one(self, doc):
            nonlocal insert_called
            insert_called = True

    class FakeDb:
        movies = FakeCol()

        def command(self, cmd):
            if cmd == "ping":
                return {"ok": 1}
            if cmd == "connectionStatus":
                return {
                    "authInfo": {
                        "authenticatedUserRoles": [
                            {"role": "readWrite", "db": "peliculas-proyectos"}
                        ]
                    }
                }
            return {}

    monkeypatch.setattr("main.get_db", lambda: FakeDb())
    res = check_mongo()
    assert res["status"] == "degraded"
    assert res["role"] == "readWrite"
    assert "error" in res
    assert insert_called is False


def test_user_service_can_access_movies_batch(monkeypatch):
    class FakeCol:
        def find(self, *args, **kwargs):
            return [{"_id": "m1", "title": "Test Movie"}]

    class FakeDb:
        movies = FakeCol()

    monkeypatch.setattr("main.get_db", lambda: FakeDb())

    token = MOCK_TOKENS["user_service"]
    resp = client.post(
        "/movies/batch",
        json={"movie_ids": ["m1"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["id"] == "m1"


def test_user_service_cannot_access_unauthorized_endpoints():
    token = MOCK_TOKENS["user_service"]
    headers = {"Authorization": f"Bearer {token}"}

    resp_movies = client.get("/movies", headers=headers)
    assert resp_movies.status_code == 403

    resp_reviews_batch = client.post(
        "/reviews/batch",
        json={"review_ids": ["r1"]},
        headers=headers,
    )
    assert resp_reviews_batch.status_code == 403

