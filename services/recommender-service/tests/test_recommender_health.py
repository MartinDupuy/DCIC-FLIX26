from unittest.mock import patch

from domain import Movie
from fastapi import status
from fastapi.testclient import TestClient
from main import app
from state import RecommenderState, RecommenderStatus


def test_health_waiting_state() -> None:
    state = RecommenderState()
    state.status = RecommenderStatus.WAITING

    rabbit_res = {"status": "connected", "user": "recommender_service"}
    with patch("main.check_rabbitmq", return_value=rabbit_res), \
         patch.object(app.state, "recommender_state", state):
        client = TestClient(app)
        response = client.get("/health")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["status"] == "healthy"
        assert data["details"]["status"] == "waiting"
        assert data["details"]["movies_count"] == 0
        assert data["details"]["reviews_count"] == 0


def test_health_building_state() -> None:
    state = RecommenderState()
    state.status = RecommenderStatus.BUILDING
    state.movies = [Movie(id="m1"), Movie(id="m2")]
    state.movies_count = 2
    state.reviews_count = 5

    rabbit_res = {"status": "connected", "user": "recommender_service"}
    with patch("main.check_rabbitmq", return_value=rabbit_res), \
         patch.object(app.state, "recommender_state", state):
        client = TestClient(app)
        response = client.get("/health")
        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["status"] == "healthy"
        assert data["details"]["status"] == "building"
        assert data["details"]["movies_count"] == 2
        assert data["details"]["reviews_count"] == 5


def test_health_rabbitmq_disconnected() -> None:
    state = RecommenderState()
    err_res = {"status": "disconnected", "error": "timeout"}
    with patch("main.check_rabbitmq", return_value=err_res), \
         patch.object(app.state, "recommender_state", state):
        client = TestClient(app)
        response = client.get("/health")
        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["status"] == "unhealthy"


def test_health_failed_state_exposes_recovery_details() -> None:
    state = RecommenderState()
    state.status = RecommenderStatus.FAILED
    state.recovery_attempts = 2
    state.last_error = "data-reader unreachable"

    rabbit_res = {"status": "connected", "user": "recommender_service"}
    with patch("main.check_rabbitmq", return_value=rabbit_res), \
         patch.object(app.state, "recommender_state", state):
        client = TestClient(app)
        response = client.get("/health")
        assert response.status_code == status.HTTP_200_OK
        details = response.json()["details"]
        assert details["status"] == "failed"
        assert details["recovery_attempts"] == 2
        assert details["last_error"] == "data-reader unreachable"
