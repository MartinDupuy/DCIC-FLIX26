from flix_common.health import (
    HealthStatus,
    create_health_response,
)


def test_create_health_response_defaults():
    res = create_health_response(service="catalog-service")
    assert res.service == "catalog-service"
    assert res.status == HealthStatus.HEALTHY
    assert res.details == {}
    assert res.timestamp is not None


def test_create_health_response_with_details_and_status():
    res = create_health_response(
        service="data-reader",
        status="degraded",
        details={"mongo": "connected", "queue": "idle"},
    )
    assert res.status == HealthStatus.DEGRADED
    assert res.details["mongo"] == "connected"


def test_health_response_serialization():
    res = create_health_response(service="user-service")
    dumped = res.model_dump()
    assert dumped["service"] == "user-service"
    assert dumped["status"] == "healthy"
