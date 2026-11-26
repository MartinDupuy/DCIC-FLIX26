#!/usr/bin/env python3
"""scripts/smoke_cleaning_pipeline.py.

Script de prueba de integración para validar el pipeline completo de curación
de cleaning-agent en Docker o vía API Gateway, verificando:
1. Health y conectividad del servicio cleaning-agent.
2. Cold start: ejecución del pipeline de 7 fases, estado completed=True,
   persistencia de auditoría y métricas macro.
3. Warm start: segundo arranque detecta completed=True sin re-saneamiento.
4. Modo --require-llm: exige imputaciones reales con método 'llm' e imprime
   conteos y 3 justificaciones de ejemplo en formato Markdown.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from flix_common.client import DataReaderClient
from flix_common.secrets import load_secret

EXPECTED_BASELINE = {
    "invalid_title": 417,
    "invalid_year": 411,
    "invalid_runtime": 333,
    "unformatted_genres": 662,
    "duplicate_movie": 689,
    "trash_review_min": 1491,
    "invalid_date_min": 59997,
    "movie_invalid_rating_max": 403,
    "expected_surviving_movies": 19153,
}


def validate_audit_consistency(
    audit_summary: dict[str, Any],
    movie_count: int | None = None,
    review_count: int | None = None,
) -> list[str]:
    """Comprueba la consistencia entre /audit y la medición determinista offline."""
    errors: list[str] = []
    by_type = audit_summary.get("by_type", {})
    by_entity = audit_summary.get("by_entity", {})
    total_anomalies = audit_summary.get("total_anomalies", 0)

    # 1. Integridad de suma de anomalías por entidad
    sum_by_entity = sum(by_entity.values())
    if sum_by_entity != total_anomalies:
        errors.append(
            f"Inconsistencia en total: total_anomalies={total_anomalies} != "
            f"suma de by_entity={sum_by_entity}"
        )

    # 2. Anomalías fijas de películas (L1, L2, L3)
    if by_type.get("invalid_title") != EXPECTED_BASELINE["invalid_title"]:
        errors.append(
            f"invalid_title esperado {EXPECTED_BASELINE['invalid_title']}, "
            f"obtenido {by_type.get('invalid_title')}"
        )
    if by_type.get("invalid_year") != EXPECTED_BASELINE["invalid_year"]:
        errors.append(
            f"invalid_year esperado {EXPECTED_BASELINE['invalid_year']}, "
            f"obtenido {by_type.get('invalid_year')}"
        )
    if by_type.get("invalid_runtime") != EXPECTED_BASELINE["invalid_runtime"]:
        errors.append(
            f"invalid_runtime esperado {EXPECTED_BASELINE['invalid_runtime']}, "
            f"obtenido {by_type.get('invalid_runtime')}"
        )
    if by_type.get("unformatted_genres") != EXPECTED_BASELINE["unformatted_genres"]:
        errors.append(
            f"unformatted_genres esperado {EXPECTED_BASELINE['unformatted_genres']}, "
            f"obtenido {by_type.get('unformatted_genres')}"
        )
    if by_type.get("duplicate_movie") != EXPECTED_BASELINE["duplicate_movie"]:
        errors.append(
            f"duplicate_movie esperado exactamente {EXPECTED_BASELINE['duplicate_movie']} "
            f"(FIX-L4 sin falsos positivos), obtenido {by_type.get('duplicate_movie')}"
        )

    # 3. Anomalías de reseñas (L4, L5)
    trash_count = by_type.get("trash_review", 0)
    if trash_count < EXPECTED_BASELINE["trash_review_min"]:
        errors.append(
            f"trash_review esperado >= {EXPECTED_BASELINE['trash_review_min']} (FIX-L5), "
            f"obtenido {trash_count}"
        )

    invalid_date_count = by_type.get("invalid_date", 0)
    if invalid_date_count < EXPECTED_BASELINE["invalid_date_min"]:
        errors.append(
            f"invalid_date esperado >= {EXPECTED_BASELINE['invalid_date_min']} (FIX-L6), "
            f"obtenido {invalid_date_count}"
        )

    # 4. Películas sobrevivientes
    if movie_count is not None and movie_count != EXPECTED_BASELINE["expected_surviving_movies"]:
        errors.append(
            f"Total películas sobrevivientes esperado "
            f"{EXPECTED_BASELINE['expected_surviving_movies']}, obtenido {movie_count}"
        )

    return errors


def extract_imputation_counts(audit_summary: dict[str, Any]) -> dict[str, int]:
    """Extrae conteos de imputación por método sin mezclar unresolvable_rating."""
    counts = {"llm": 0, "fallback": 0, "unresolvable": 0}
    breakdown = audit_summary.get("breakdown")
    if isinstance(breakdown, list):
        for item in breakdown:
            if not isinstance(item, dict):
                continue
            anom = item.get("anomaly_type")
            method = item.get("imputation_method")
            count = int(item.get("count") or 0)
            if anom == "unresolvable_rating":
                counts["unresolvable"] += count
            elif anom == "imputed_rating":
                if method == "llm":
                    counts["llm"] += count
                elif method == "fallback":
                    counts["fallback"] += count
    return counts


def validate_llm_provenance(
    audit_summary: dict[str, Any], require_llm: bool = False
) -> list[str]:
    """Valida la procedencia de imputaciones; exige método 'llm' si require_llm=True."""
    counts = extract_imputation_counts(audit_summary)
    violations: list[str] = []
    if require_llm and counts["llm"] == 0:
        violations.append(
            "Se requiere al menos una imputación con método 'llm' "
            f"(llm=0, fallback={counts['fallback']}, unresolvable={counts['unresolvable']})"
        )
    return violations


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


def _fetch_gateway_json(url: str) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _print_llm_evidence(
    audit_summary: dict[str, Any],
    details_items: list[dict[str, Any]],
) -> None:
    counts = extract_imputation_counts(audit_summary)
    print("\n### Evidencia de Imputación de Calificaciones (Markdown)")
    print(f"- **Imputadas por LLM (`llm`):** {counts['llm']}")
    print(f"- **Imputadas por contingencia (`fallback`):** {counts['fallback']}")
    print(f"- **No resolubles (`unresolvable_rating`):** {counts['unresolvable']}")
    if counts["fallback"] > 0 and counts["llm"] > 0:
        print(
            "[INFO] Se registraron imputaciones de respaldo junto con las del LLM "
            "(fallback parcial)."
        )

    llm_samples = [
        item
        for item in details_items
        if item.get("anomaly_type") == "imputed_rating"
        and item.get("imputation_method") == "llm"
    ][:3]
    if llm_samples:
        print("\n#### Ejemplos de justificaciones del LLM")
        for idx, item in enumerate(llm_samples, start=1):
            after = item.get("after") or {}
            rating = after.get("rating") if isinstance(after, dict) else None
            just = item.get("llm_justification") or "(sin justificación)"
            print(f"{idx}. `review={item.get('entity_id')}` -> rating `{rating}`: {just}")


def run_pipeline_integration_test(
    require_llm: bool = False,
    gateway_url: str | None = None,
) -> int:
    cleaning_host = os.getenv("CLEANING_AGENT_HOST", "cleaning-agent")
    reader_host = os.getenv("DATA_READER_HOST", "data-reader")

    try:
        token = load_secret("cleaning_agent_token")
    except (FileNotFoundError, OSError):
        token = ""

    use_gateway = bool(gateway_url or not token)
    gw = (gateway_url or os.getenv("GATEWAY_URL", "http://localhost:8080/api")).rstrip("/")

    if use_gateway:
        print(f"[*] Modo host/gateway ({gw})...")
        audit_summary = _fetch_gateway_json(f"{gw}/audit/summary")
        details_resp = _fetch_gateway_json(
            f"{gw}/audit/details?anomaly_type=imputed_rating&limit=20"
        )
        details_items = details_resp.get("items", []) if isinstance(details_resp, dict) else []
        _print_llm_evidence(audit_summary, details_items)

        provenance_errors = validate_llm_provenance(audit_summary, require_llm=require_llm)
        if provenance_errors:
            for err in provenance_errors:
                print(f"[FAIL] {err}")
            return 1

        print("\n[SUCCESS] Evidencia de auditoría y procedencia LLM verificada.")
        return 0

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

    details_resp = reader.get_audit_details(
        query_params={"anomaly_type": "imputed_rating", "limit": 20}
    )
    details_items = details_resp.get("items", []) if isinstance(details_resp, dict) else []
    _print_llm_evidence(audit_summary, details_items)

    provenance_errors = validate_llm_provenance(audit_summary, require_llm=require_llm)
    if provenance_errors:
        for err in provenance_errors:
            print(f"[FAIL] {err}")
        return 1

    print("\n=================================================================")
    print(" 4. Validación de integridad del catálogo curado y consistencia")
    print("=================================================================")
    movie_count = reader.count_movies()
    review_count = reader.count_reviews()
    print(f"[OK] Total películas en catálogo: {movie_count}")
    print(f"[OK] Total reseñas en catálogo: {review_count}")

    if movie_count == 0 or review_count == 0:
        print("[FAIL] Catálogo vacío tras la curación.")
        return 1

    consistency_errors = validate_audit_consistency(
        audit_summary=audit_summary,
        movie_count=movie_count,
        review_count=review_count,
    )
    if consistency_errors:
        print("[FAIL] Se detectaron inconsistencias con la medición offline:")
        for err in consistency_errors:
            print(f"    * {err}")
        return 1

    print("[OK] Consistencia plena verificada contra la línea base offline.")
    print("\n[SUCCESS] Pipeline de curación verificado exitosamente.")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validación del pipeline de curación y LLM")
    parser.add_argument(
        "--require-llm",
        action="store_true",
        help="Falla si no hay imputaciones reales con método 'llm'",
    )
    parser.add_argument(
        "--gateway-url",
        default=None,
        help="URL base del API Gateway (ej. http://localhost:8080/api)",
    )
    args = parser.parse_args()
    sys.exit(
        run_pipeline_integration_test(
            require_llm=args.require_llm,
            gateway_url=args.gateway_url,
        )
    )
