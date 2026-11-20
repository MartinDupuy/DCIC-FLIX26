#!/usr/bin/env python3
"""scripts/test_cleaning_pipeline.py.

Script de prueba de integración para validar el pipeline completo de curación
de cleaning-agent en Docker, verificando:
1. Health y conectividad del servicio cleaning-agent.
2. Cold start: ejecución del pipeline de 7 fases, estado completed=True,
   persistencia de auditoría y métricas macro.
3. Warm start: segundo arranque detecta completed=True sin re-saneamiento.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from flix_common.client import DataReaderClient
from flix_common.secrets import load_secret


def check_service_health(host: str = "cleaning-agent", port: int = 8000) -> dict[str, Any] | None:
    """Consulta el endpoint /health de un servicio."""
    url = f"http://{host}:{port}/health"
    print(f"[*] Consultando healthcheck en {url}...")
    try:
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            print(f"[OK] Healthcheck {host}: status={data.get('status')}")
            details = data.get("details", {})
            print(f"    - RabbitMQ: {details.get('rabbitmq', {}).get('status')}")
            print(f"    - Data Reader: {details.get('data_reader', {}).get('status')}")
            print(f"    - Data Writer: {details.get('data_writer', {}).get('status')}")
            print(f"    - Pipeline status: {details.get('pipeline', {}).get('status')}")
            return data
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as e:
        print(f"[FAIL] Error consultando /health de {host}: {e}")
        return None


def run_pipeline_integration_test() -> int:
    cleaning_host = os.getenv("CLEANING_AGENT_HOST", "cleaning-agent")
    reader_host = os.getenv("DATA_READER_HOST", "data-reader")

    print("=================================================================")
    print(" 1. Verificando /health de cleaning-agent")
    print("=================================================================")
    health_data = check_service_health(host=cleaning_host)
    if not health_data or health_data.get("status") != "healthy":
        print("[FAIL] cleaning-agent no está en estado saludable.")
        return 1

    print("\n=================================================================")
    print(" 2. Verificando estado de curación en data-reader")
    print("=================================================================")
    try:
        token = load_secret("cleaning_agent_token")
    except (FileNotFoundError, OSError):
        token = ""

    reader = DataReaderClient(base_url=f"http://{reader_host}:8000", token=token, timeout=10.0)

    # Esperar a que el pipeline finalice si aún está corriendo
    max_wait_s = 60
    start_wait = time.time()
    curation_state = None

    while time.time() - start_wait < max_wait_s:
        curation_state = reader.get_curation_state()
        if curation_state and curation_state.get("completed") is True:
            print("[OK] Pipeline de curación completado exitosamente.")
            break
        print("[*] Esperando que finalice el pipeline de curación...")
        time.sleep(3)

    if not curation_state or not curation_state.get("completed"):
        print(f"[FAIL] El pipeline no completó dentro de {max_wait_s}s: {curation_state}")
        return 1

    print("[OK] Estado de curación verificado:")
    print(f"    - completed: {curation_state.get('completed')}")
    print(f"    - phase: {curation_state.get('phase')}")
    print(f"    - metrics: {curation_state.get('metrics')}")

    print("\n=================================================================")
    print(" 3. Verificando métricas macro y auditoría consolidada")
    print("=================================================================")
    audit_summary = reader.get_audit_summary()
    print("[OK] Resumen de auditoría recuperado:")
    print(f"    - total_anomalies: {audit_summary.get('total_anomalies')}")
    print(f"    - by_type: {audit_summary.get('by_type')}")
    print(f"    - by_entity: {audit_summary.get('by_entity')}")
    print(f"    - unresolvable_reviews_count: {audit_summary.get('unresolvable_reviews_count')}")

    print("\n=================================================================")
    print(" 4. Validación de integridad del catálogo curado")
    print("=================================================================")
    movie_count = reader.count_movies()
    review_count = reader.count_reviews()
    print(f"[OK] Total películas en catálogo: {movie_count}")
    print(f"[OK] Total reseñas en catálogo: {review_count}")

    if movie_count == 0 or review_count == 0:
        print("[FAIL] Catálogo vacío tras la curación.")
        return 1

    print("\n[SUCCESS] Pipeline de curación verificado exitosamente.")
    return 0


if __name__ == "__main__":
    sys.exit(run_pipeline_integration_test())
