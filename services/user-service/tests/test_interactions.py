import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from main import (
    app,
    get_publisher,
    get_reader_client,
    invalidate_status_cache,
    invalidate_users_cache,
)

client = TestClient(app)

VALID_UUID = str(uuid.uuid4())


@pytest.fixture(autouse=True)
def reset_state():
    invalidate_users_cache()
    invalidate_status_cache()
    yield
    invalidate_users_cache()
    invalidate_status_cache()


# ---------------------------------------------------------------------------
# Tests de POST /interactions
# ---------------------------------------------------------------------------
@patch("main.get_system_phase")
def test_create_interaction_success_with_generated_id(mock_get_phase):
    """Valida publicación exitosa en fase ready con interacción válida."""
    mock_get_phase.return_value = "ready"

    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001", "user_name": "Alice"}
    mock_reader.get_movie_by_id.return_value = {"id": "mov_001", "title": "Inception"}

    mock_publisher = AsyncMock()

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 5,
            "comment": "Una de las mejores películas de ciencia ficción de todos los tiempos",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_202_ACCEPTED
        data = resp.json()
        assert data["status"] == "accepted"
        assert "interaction_id" in data
        assert uuid.UUID(data["interaction_id"])  # Debe ser UUID válido

        # Verificar que el mensaje llegó al publicador
        mock_publisher.publish_interaction.assert_awaited_once()
        sent_interaction = mock_publisher.publish_interaction.call_args[0][0]
        assert sent_interaction.payload.user_id == "usr_0001"
        assert sent_interaction.payload.movie_id == "mov_001"
        assert sent_interaction.payload.rating == 5
        assert (
            sent_interaction.payload.comment
            == "Una de las mejores películas de ciencia ficción de todos los tiempos"
        )
        assert sent_interaction.message_id == data["interaction_id"]

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
def test_create_interaction_success_with_client_idempotency_key(mock_get_phase):
    """Propaga el idempotency_key provisto por el cliente como interaction_id."""
    mock_get_phase.return_value = "ready"

    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_movie_by_id.return_value = {"id": "mov_001"}

    mock_publisher = AsyncMock()

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 4,
            "comment": "Muy buena producción y actuaciones destacadas",
            "idempotency_key": VALID_UUID,
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_202_ACCEPTED
        data = resp.json()
        assert data["interaction_id"] == VALID_UUID

        sent_interaction = mock_publisher.publish_interaction.call_args[0][0]
        assert sent_interaction.message_id == VALID_UUID
        assert sent_interaction.payload.idempotency_key == VALID_UUID

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
def test_create_interaction_rejected_when_not_ready(mock_get_phase):
    """Rechaza con 409 Conflict si el sistema no está en fase ready (§4.A.3 y §7.6)."""
    mock_get_phase.return_value = "curating"

    mock_publisher = AsyncMock()
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 5,
            "comment": "Gran película, imperdible de ver",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_409_CONFLICT
        assert "fase 'curating'" in resp.json()["detail"]
        mock_publisher.publish_interaction.assert_not_called()

    finally:
        app.dependency_overrides.clear()


@patch("main.urlopen")
def test_create_interaction_rejected_catalog_status_down(mock_urlopen):
    """Rechaza con 503 Service Unavailable si no puede contactar a catalog-service."""
    mock_urlopen.side_effect = OSError("Connection refused")

    mock_publisher = AsyncMock()
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 5,
            "comment": "Gran película, imperdible de ver",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert "no disponible para verificar estado" in resp.json()["detail"]
        mock_publisher.publish_interaction.assert_not_called()

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
def test_create_interaction_rejected_user_not_found(mock_get_phase):
    """Rechaza con 422 si el user_id no existe en la base."""
    mock_get_phase.return_value = "ready"

    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = None

    mock_publisher = AsyncMock()
    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_nonexistent",
            "movie_id": "mov_001",
            "rating": 5,
            "comment": "Comentario perfectamente válido pero usuario no existe",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert "Usuario 'usr_nonexistent' no encontrado" in resp.json()["detail"]
        mock_publisher.publish_interaction.assert_not_called()

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
def test_create_interaction_rejected_movie_not_found(mock_get_phase):
    """Rechaza con 422 si el movie_id no existe en el catálogo."""
    mock_get_phase.return_value = "ready"

    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_movie_by_id.return_value = None

    mock_publisher = AsyncMock()
    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_nonexistent",
            "rating": 5,
            "comment": "Comentario válido pero la película no existe",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        assert "Película 'mov_nonexistent' no encontrada" in resp.json()["detail"]
        mock_publisher.publish_interaction.assert_not_called()

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
@pytest.mark.parametrize(
    "invalid_comment",
    [
        "",  # Vacío
        "   ",  # Solo espacios
        "Corta",  # < 10 caracteres
        "ok",  # Trash pattern
        "sin comentario",  # Trash pattern
        "no comment",  # Trash pattern
        "????????????",  # Solo signos de puntuación repetidos
        "............",  # Solo puntos
        "a" * 1001,  # > 1000 caracteres
    ],
)
def test_create_interaction_rejected_invalid_comment(mock_get_phase, invalid_comment):
    """Rechaza con 422 comentarios espurios, vacíos, muy cortos o muy largos."""
    mock_get_phase.return_value = "ready"

    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_movie_by_id.return_value = {"id": "mov_001"}

    mock_publisher = AsyncMock()
    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 5,
            "comment": invalid_comment,
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        mock_publisher.publish_interaction.assert_not_called()

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
@pytest.mark.parametrize("invalid_rating", [0, 6, -1, 10, "cinco"])
def test_create_interaction_rejected_invalid_rating(mock_get_phase, invalid_rating):
    """Rechaza con 422 ratings fuera del rango entero 1..5."""
    mock_get_phase.return_value = "ready"

    mock_publisher = AsyncMock()
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": invalid_rating,
            "comment": "Comentario válido de longitud apropiada",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        mock_publisher.publish_interaction.assert_not_called()

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
def test_create_interaction_rejected_invalid_uuid(mock_get_phase):
    """Rechaza con 422 si idempotency_key no es un UUID válido."""
    mock_get_phase.return_value = "ready"

    mock_publisher = AsyncMock()
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 4,
            "comment": "Comentario válido de longitud apropiada",
            "idempotency_key": "not-a-valid-uuid",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
        mock_publisher.publish_interaction.assert_not_called()

    finally:
        app.dependency_overrides.clear()


@patch("main.get_system_phase")
def test_create_interaction_rabbitmq_down_fails_with_503(mock_get_phase):
    """Falla con 503 si el broker de mensajería falla al encolar sin perder el mensaje."""
    mock_get_phase.return_value = "ready"

    mock_reader = MagicMock()
    mock_reader.get_user_by_id.return_value = {"user_id": "usr_0001"}
    mock_reader.get_movie_by_id.return_value = {"id": "mov_001"}

    mock_publisher = AsyncMock()
    mock_publisher.publish_interaction.side_effect = RuntimeError("Broker connection failed")

    app.dependency_overrides[get_reader_client] = lambda: mock_reader
    app.dependency_overrides[get_publisher] = lambda: mock_publisher

    try:
        payload = {
            "user_id": "usr_0001",
            "movie_id": "mov_001",
            "rating": 5,
            "comment": "Comentario válido de longitud apropiada para verificar error 503",
        }
        resp = client.post("/interactions", json=payload)
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert "Broker de mensajería no disponible" in resp.json()["detail"]

    finally:
        app.dependency_overrides.clear()
