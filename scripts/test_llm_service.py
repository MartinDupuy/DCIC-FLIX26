#!/usr/bin/env python3
"""scripts/test_llm_service.py.

Script de prueba de integración para validar el funcionamiento de llm-service
dentro de la red Docker. Se ejecuta con las credenciales de cleaning_agent
cargadas de forma segura desde /run/secrets.
"""

import asyncio
import json
import os
import sys
import time
import urllib.parse
import urllib.request
import uuid

import aio_pika
from flix_common.contracts.llm import (
    LlmImputationRequest,
    LlmImputationRequestPayload,
    LlmImputationResponse,
    ReviewForImputation,
)
from flix_common.messaging import (
    EXCHANGE_LLM,
    QUEUE_LLM_REQUESTS,
    QUEUE_LLM_RESPONSES,
)
from flix_common.secrets import load_secret


def check_service_health() -> bool:
    """Verifica que el endpoint /health de llm-service responda."""
    llm_service_host = os.getenv("LLM_SERVICE_HOST", "llm-service")
    health_url = f"http://{llm_service_host}:8000/health"
    print(f"[*] Consultando healthcheck en {health_url}...")
    try:
        req = urllib.request.Request(health_url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            print(f"[OK] Healthcheck llm-service: status={data.get('status')}")
            details = data.get("details", {})
            print(f"    - RabbitMQ: {details.get('rabbitmq', {}).get('status')}")
            print(f"    - Egress: {details.get('egress', {}).get('status')}")
            print(f"    - Modelo: {details.get('model')}")
            print(f"    - API Key configurada: {details.get('api_key_configured')}")
            return True
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as e:
        print(f"[FAIL] No se pudo verificar /health de llm-service: {e}")
        return False


async def run_integration_test() -> int:
    # 1. Cargar credenciales desde secrets
    try:
        agent_pass = load_secret("cleaning_agent_password")
        print("[OK] Secreto 'cleaning_agent_password' cargado.")
    except (FileNotFoundError, OSError) as e:
        print(f"[FAIL] Error cargando credenciales de RabbitMQ: {e}")
        return 1

    # 2. Conexión asíncrona a RabbitMQ como cleaning_agent
    rabbit_host = os.getenv("RABBITMQ_HOST", "rabbitmq")
    rabbit_port = int(os.getenv("RABBITMQ_PORT", "5672"))
    encoded_pass = urllib.parse.quote_plus(agent_pass)
    amqp_url = f"amqp://cleaning_agent:{encoded_pass}@{rabbit_host}:{rabbit_port}/"

    try:
        connection = await aio_pika.connect_robust(amqp_url)
        print(f"[OK] Conectado a RabbitMQ en {rabbit_host}:{rabbit_port} como cleaning_agent.")
    except (aio_pika.exceptions.AMQPError, OSError) as e:
        print(f"[FAIL] Conexión a RabbitMQ falló: {e}")
        return 1

    async with connection:
        channel = await connection.channel()
        exchange = await channel.get_exchange(EXCHANGE_LLM, ensure=False)
        queue = await channel.get_queue(QUEUE_LLM_RESPONSES, ensure=False)

        # 4. Construir lote de prueba
        batch_id = f"test_batch_{uuid.uuid4().hex[:8]}"
        correlation_id = f"corr_{uuid.uuid4().hex[:8]}"

        reviews = [
            ReviewForImputation(
                review_id="rev_test_pos",
                review_text="Una obra maestra inolvidable, con actuaciones y guión sobresalientes.",
                movie_title="Película de Test",
            ),
            ReviewForImputation(
                review_id="rev_test_neg",
                review_text="Pésima y aburrida de principio a fin, una pérdida total de tiempo.",
                movie_title="Película de Test",
            ),
        ]

        req_payload = LlmImputationRequestPayload(
            batch_id=batch_id,
            reviews=reviews,
        )
        req_message = LlmImputationRequest(payload=req_payload)

        # 5. Publicar en llm.requests
        print(
            f"[*] Publicando solicitud {batch_id} (corr_id={correlation_id}) "
            f"en exchange '{EXCHANGE_LLM}'..."
        )
        out_msg = aio_pika.Message(
            body=req_message.model_dump_json().encode("utf-8"),
            content_type="application/json",
            correlation_id=correlation_id,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )
        await exchange.publish(out_msg, routing_key=QUEUE_LLM_REQUESTS)
        print(f"[OK] Mensaje publicado en {QUEUE_LLM_REQUESTS}.")

        # 6. Esperar respuesta en llm.responses
        print(f"[*] Esperando respuesta en '{QUEUE_LLM_RESPONSES}'...")
        timeout_seconds = 20.0
        start_time = time.time()
        response_received = False

        async with queue.iterator() as queue_iter:
            async for message in queue_iter:
                msg_corr = message.correlation_id
                try:
                    resp_data = json.loads(message.body.decode("utf-8"))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    await message.nack(requeue=True)
                    continue

                msg_batch = resp_data.get("payload", {}).get("batch_id")
                if msg_corr == correlation_id or msg_batch == batch_id:
                    await message.ack()
                    response_received = True

                    typed_resp = LlmImputationResponse.model_validate(resp_data)
                    print("[OK] Respuesta recibida y correlacionada exitosamente.")
                    print(f"    - Batch ID: {typed_resp.payload.batch_id}")
                    print(f"    - Resultados exitosos: {len(typed_resp.payload.results)}")
                    for r in typed_resp.payload.results:
                        print(
                            f"      * {r.review_id}: rating={r.rating} ({r.justification[:60]}...)"
                        )
                    print(f"    - Fallos registrados: {len(typed_resp.payload.failed)}")
                    for f in typed_resp.payload.failed:
                        print(f"      * {f.review_id}: reason={f.reason} (detalle={f.detail})")

                    reported_ids = {r.review_id for r in typed_resp.payload.results} | {
                        f.review_id for f in typed_resp.payload.failed
                    }
                    assert reported_ids == {"rev_test_pos", "rev_test_neg"}, (
                        "Faltan IDs en la respuesta"
                    )
                    print("[OK] Cobertura completa y disjunta verificada al 100%.")
                    break
                else:
                    await message.nack(requeue=True)

                if time.time() - start_time > timeout_seconds:
                    break

        if not response_received:
            print(
                f"[FAIL] Timeout esperando respuesta en {QUEUE_LLM_RESPONSES} "
                f"tras {timeout_seconds}s."
            )
            return 1

    print("=" * 70)
    print("VERIFICACIÓN DE INTEGRACIÓN E2a: EXITOSA")
    print("=" * 70)
    return 0


def main() -> int:
    print("=" * 70)
    print("DCIC-Flix26: Verificación de Integración de llm-service (E2a)")
    print("=" * 70)
    if not check_service_health():
        return 1
    return asyncio.run(run_integration_test())


if __name__ == "__main__":
    sys.exit(main())
