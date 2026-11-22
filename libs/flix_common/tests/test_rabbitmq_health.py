import sys
from unittest.mock import AsyncMock, patch

import pytest
from flix_common.rabbitmq import check_rabbitmq_health, check_rabbitmq_health_async


@pytest.mark.anyio
async def test_check_rabbitmq_health_async_success():
    mock_conn = AsyncMock()
    mock_conn.close = AsyncMock()

    with patch("aio_pika.connect", new_callable=AsyncMock, return_value=mock_conn) as mock_connect:
        result = await check_rabbitmq_health_async(
            user="test_user",
            password="test_password",
            host="localhost",
            port=5672,
        )
        assert result["status"] == "connected"
        assert result["user"] == "test_user"
        mock_connect.assert_called_once()
        mock_conn.close.assert_awaited_once()


@pytest.mark.anyio
async def test_check_rabbitmq_health_async_failure():
    with patch(
        "aio_pika.connect",
        new_callable=AsyncMock,
        side_effect=ConnectionRefusedError("Connection refused"),
    ):
        result = await check_rabbitmq_health_async(
            user="test_user",
            password="test_password",
        )
        assert result["status"] == "disconnected"
        assert "Connection refused" in result["error"]


@pytest.mark.anyio
async def test_check_rabbitmq_health_async_import_error():
    with patch.dict(sys.modules, {"aio_pika": None}):
        result = await check_rabbitmq_health_async(
            user="test_user",
            password="test_password",
        )
        assert result["status"] == "disconnected"
        assert "aio-pika no está instalado" in result["error"]


def test_check_rabbitmq_health_sync_success():
    mock_conn = AsyncMock()
    mock_conn.close = AsyncMock()

    with patch("aio_pika.connect", new_callable=AsyncMock, return_value=mock_conn):
        result = check_rabbitmq_health(
            user="test_user",
            password="test_password",
        )
        assert result["status"] == "connected"
        assert result["user"] == "test_user"


def test_check_rabbitmq_health_sync_failure():
    with patch(
        "aio_pika.connect",
        new_callable=AsyncMock,
        side_effect=OSError("Network unreachable"),
    ):
        result = check_rabbitmq_health(
            user="test_user",
            password="test_password",
        )
        assert result["status"] == "disconnected"
        assert "Network unreachable" in result["error"]
