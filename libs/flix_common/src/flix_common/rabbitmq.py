"""Módulo de utilidades y comprobaciones de RabbitMQ usando aio-pika."""

import asyncio
import concurrent.futures
from typing import Any

from flix_common.logger import setup_logger

logger = setup_logger("flix_common.rabbitmq")


async def check_rabbitmq_health_async(
    user: str,
    password: str,
    host: str = "rabbitmq",
    port: int = 5672,
    timeout: float = 2.0,
) -> dict[str, Any]:
    """Verifica asíncronamente la conectividad y autenticación con RabbitMQ usando aio-pika."""
    try:
        import aio_pika
    except ImportError:
        logger.error("aio-pika no está instalado. Instale flix-common[amqp]")
        return {
            "status": "disconnected",
            "error": "aio-pika no está instalado. Instale flix-common[amqp].",
        }

    try:
        connection = await asyncio.wait_for(
            aio_pika.connect(
                host=host,
                port=port,
                login=user,
                password=password,
                timeout=timeout,
            ),
            timeout=timeout,
        )
        await connection.close()
        return {
            "status": "connected",
            "user": user,
        }
    except Exception as e:
        logger.error(f"Error al conectar con RabbitMQ: {e}")
        return {
            "status": "disconnected",
            "error": str(e),
        }


def check_rabbitmq_health(
    user: str,
    password: str,
    host: str = "rabbitmq",
    port: int = 5672,
    timeout: float = 2.0,
) -> dict[str, Any]:
    """Versión síncrona/bloqueante para endpoints de health tradicionales."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None and loop.is_running():
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(
                asyncio.run,
                check_rabbitmq_health_async(
                    user=user,
                    password=password,
                    host=host,
                    port=port,
                    timeout=timeout,
                ),
            ).result(timeout=timeout + 1.0)

    return asyncio.run(
        check_rabbitmq_health_async(
            user=user,
            password=password,
            host=host,
            port=port,
            timeout=timeout,
        )
    )
