"""Pruebas unitarias para FastAPI app, endpoints /health y ciclo de vida (Commit 5)."""

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import main
from fastapi import status
from fastapi.testclient import TestClient
from flix_common.client import DataReaderClientError
from flix_common.health import HealthStatus
from main import app


def test_root_endpoint() -> None:
    with (
        patch("main.run_curation_task", new_callable=AsyncMock),
        TestClient(app) as client,
    ):
        resp = client.get("/")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["service"] == "cleaning-agent"
        assert data["status"] == "running"


def test_health_healthy() -> None:
    with (
        patch("main.run_curation_task", new_callable=AsyncMock),
        patch(
            "main.check_rabbitmq", return_value={"status": "connected", "user": "cleaning_agent"}
        ),
        patch(
            "main.check_data_reader",
            return_value={"status": "connected", "details": {"status": "healthy"}},
        ),
        patch(
            "main.check_data_writer",
            return_value={"status": "connected", "details": {"status": "healthy"}},
        ),
        patch.dict(
            "main.pipeline_runtime_info", {"status": "completed", "phase": "done", "error": None}
        ),
        TestClient(app) as client,
    ):
        resp = client.get("/health")
        assert resp.status_code == status.HTTP_200_OK
        data = resp.json()
        assert data["service"] == "cleaning-agent"
        assert data["status"] == HealthStatus.HEALTHY
        assert data["details"]["rabbitmq"]["status"] == "connected"
        assert data["details"]["data_reader"]["status"] == "connected"
        assert data["details"]["data_writer"]["status"] == "connected"


def test_health_unhealthy_when_reader_fails() -> None:
    with (
        patch("main.run_curation_task", new_callable=AsyncMock),
        patch("main.check_rabbitmq", return_value={"status": "connected"}),
        patch(
            "main.check_data_reader", return_value={"status": "disconnected", "error": "timeout"}
        ),
        patch("main.check_data_writer", return_value={"status": "connected"}),
        patch.dict(
            "main.pipeline_runtime_info", {"status": "completed", "phase": "done", "error": None}
        ),
        TestClient(app) as client,
    ):
        resp = client.get("/health")
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = resp.json()
        assert data["status"] == HealthStatus.UNHEALTHY
        assert data["details"]["data_reader"]["status"] == "disconnected"


def test_health_unhealthy_when_pipeline_errors() -> None:
    with (
        patch("main.run_curation_task", new_callable=AsyncMock),
        patch("main.check_rabbitmq", return_value={"status": "connected"}),
        patch("main.check_data_reader", return_value={"status": "connected"}),
        patch("main.check_data_writer", return_value={"status": "connected"}),
        patch.dict("main.pipeline_runtime_info", {"status": "error", "error": "Fallo crítico"}),
        TestClient(app) as client,
    ):
        resp = client.get("/health")
        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = resp.json()
        assert data["status"] == HealthStatus.UNHEALTHY
        assert data["details"]["pipeline"]["status"] == "error"


def test_run_curation_task_retries_and_succeeds() -> None:
    """Verifica reintentos con backoff ante error recuperable y éxito posterior (FIX-R5)."""
    exit_mock = MagicMock()
    mock_pipeline = AsyncMock()
    mock_pipeline.run.side_effect = [
        DataReaderClientError("Timeout transitorio"),
        {"completed": True, "phase": "completed"},
    ]

    with (
        patch("main.load_secret", return_value="dummy_secret"),
        patch("main.DataReaderClient"),
        patch("main.DataWriterClient"),
        patch("main.LlmImputationOrchestrator"),
        patch("main.LifecycleEventPublisher"),
        patch("main.CleaningPipeline", return_value=mock_pipeline),
    ):
        asyncio.run(main.run_curation_task(exit_fn=exit_mock, max_retries=3, base_delay=0.001))

    assert mock_pipeline.run.call_count == 2
    assert exit_mock.call_count == 0
    assert main.pipeline_runtime_info["status"] == "completed"


def test_run_curation_task_exhausts_retries_and_terminates() -> None:
    """Verifica que al agotar reintentos se invoque exit_fn(1) para Docker restart (FIX-R5)."""
    exit_mock = MagicMock()
    mock_pipeline = AsyncMock()
    mock_pipeline.run.side_effect = DataReaderClientError("Reader no disponible")

    with (
        patch("main.load_secret", return_value="dummy_secret"),
        patch("main.DataReaderClient"),
        patch("main.DataWriterClient"),
        patch("main.LlmImputationOrchestrator"),
        patch("main.LifecycleEventPublisher"),
        patch("main.CleaningPipeline", return_value=mock_pipeline),
    ):
        asyncio.run(main.run_curation_task(exit_fn=exit_mock, max_retries=2, base_delay=0.001))

    assert mock_pipeline.run.call_count == 2
    exit_mock.assert_called_once_with(1)
