"""Pruebas unitarias para endpoints y estado de salud de llm-service (main.py)."""

from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from main import app


def test_root_endpoint() -> None:
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["service"] == "llm-service"
    assert data["status"] == "running"


def test_health_healthy() -> None:
    client = TestClient(app, raise_server_exceptions=False)

    # Simular consumidor conectado y tarea en ejecución
    mock_consumer = MagicMock()
    mock_consumer.is_connected = True
    mock_task = MagicMock()
    mock_task.done.return_value = False

    app.state.consumer = mock_consumer
    app.state.consumer_task = mock_task

    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["service"] == "llm-service"
    assert data["details"]["rabbitmq"]["status"] == "connected"
    assert data["details"]["rabbitmq"]["consumer_task_running"] is True


def test_health_unhealthy_when_rabbitmq_disconnected() -> None:
    client = TestClient(app, raise_server_exceptions=False)

    mock_consumer = MagicMock()
    mock_consumer.is_connected = False
    mock_task = MagicMock()
    mock_task.done.return_value = False

    app.state.consumer = mock_consumer
    app.state.consumer_task = mock_task

    resp = client.get("/health")
    assert resp.status_code == 503
    data = resp.json()
    assert data["status"] == "unhealthy"
    assert data["details"]["rabbitmq"]["status"] == "disconnected"


def test_health_unhealthy_when_consumer_task_dead() -> None:
    client = TestClient(app, raise_server_exceptions=False)

    mock_consumer = MagicMock()
    mock_consumer.is_connected = True
    mock_task = MagicMock()
    mock_task.done.return_value = True  # Tarea finalizada o abortada

    app.state.consumer = mock_consumer
    app.state.consumer_task = mock_task

    resp = client.get("/health")
    assert resp.status_code == 503
    data = resp.json()
    assert data["status"] == "unhealthy"
    assert data["details"]["rabbitmq"]["consumer_task_running"] is False


def test_health_healthy_without_api_key() -> None:
    """Verifica que sin clave de API el servicio /health permanezca healthy (M2)."""
    from unittest.mock import patch

    client = TestClient(app, raise_server_exceptions=False)
    mock_consumer = MagicMock()
    mock_consumer.is_connected = True
    mock_task = MagicMock()
    mock_task.done.return_value = False

    app.state.consumer = mock_consumer
    app.state.consumer_task = mock_task

    with patch("main.LLM_API_KEY", ""):
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert data["details"]["api_key_configured"] is False
