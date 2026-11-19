import auth
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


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


def test_endpoint_invalid_token(monkeypatch):
    # Token inexistente da 403
    monkeypatch.setattr(auth, "load_service_tokens", lambda: {"catalog": "valid_token_123"})
    resp = client.get("/movies", headers={"Authorization": "Bearer wrong_token"})
    assert resp.status_code == 403


def test_endpoint_unauthorized_caller_scope(monkeypatch):
    # user_service no tiene permisos sobre /movies
    monkeypatch.setattr(
        auth,
        "load_service_tokens",
        lambda: {
            "catalog": "cat_token",
            "user_service": "usr_token",
        },
    )
    # /movies permite cleaning_agent, catalog, recommender. usr_token debe dar 403
    resp = client.get("/movies", headers={"Authorization": "Bearer usr_token"})
    assert resp.status_code == 403
